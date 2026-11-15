import os
import re
import yaml
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_SEP = ':'
PACKAGE_MARKER = "__init__.py"


def build_pattern(sep):
    """Compile the ``${NAME<sep>default}`` placeholder pattern for `sep`."""
    sep_pattern = r'(' + sep + '[^}]+)?' if sep else ''
    return re.compile(r'.*?\$\{([^}{' + sep + r']+)' + sep_pattern + r'\}.*?')


DEFAULT_PATTERN = build_pattern(DEFAULT_SEP)


def find_package_root(start: Path) -> Path:
    """Topmost ancestor of `start` that is still a package (has an __init__.py)."""
    pkg_root = None
    for parent in [start.parent] + list(start.parents):
        if (parent / PACKAGE_MARKER).exists():
            pkg_root = parent
        else:
            break
    return pkg_root or start.parent


def dotted_lookup(root, dotted_name, default):
    """Walk `root` following a dotted path (``a.b.c``), falling back to `default`."""
    val = root
    try:
        for step in dotted_name.split('.'):
            val = val[step]
    except Exception:
        return default
    return val


class CustomLoader(yaml.SafeLoader):
    """Main loader with our custom tag constructors."""
    pass


class IgnoreTagsLoader(yaml.SafeLoader):
    """Helper loader that ignores/neutralizes custom tags to avoid recursion."""
    pass


def _ignore_tag(loader, node):
    # Return the node’s plain Python value without invoking our custom logic
    if isinstance(node, yaml.ScalarNode):
        return loader.construct_scalar(node)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node)
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node)
    return None


# IMPORTANT: register ignore behavior for our custom tags AND any unknown tag.
for _tag in ("!VAR", "!REF", "!ENV", "!CONF"):
    IgnoreTagsLoader.add_constructor(_tag, _ignore_tag)
IgnoreTagsLoader.add_constructor(None, _ignore_tag)


class YamlLoader:

    def __init__(self, args, config):
        self._config = config
        self._args = args
        self.yaml_file = None

        self.default_sep = DEFAULT_SEP
        self.raise_if_na = False
        self.default_value = 'N/A'
        self.pattern = build_pattern(self.default_sep)

        self.set_contructors()

    def set_contructors(self):
        # Register *only* on CustomLoader so we control where they apply
        CustomLoader.add_constructor(u'!CONF', self.constructor_conf_variables)
        CustomLoader.add_constructor(u'!ENV',  self.constructor_env_variables)
        CustomLoader.add_constructor(u'!REF',  self.constructor_ref_variables)
        CustomLoader.add_constructor(u'!VAR',  self.constructor_var_variables)

    def loader(self, filename):
        """
        Load a YAML configuration file.

        Search order:
          1) CONFIG_DIR (env override)
          2) <project_root>/configs
          3) <cwd>/configs
          4) <package_root>/configs (fallback)

        Adds metadata about the loaded file.
        """
        package_root = find_package_root(Path(__file__).resolve())
        project_root = package_root.parent

        candidates = []
        env_dir = os.getenv("CONFIG_DIR")
        if env_dir:
            candidates.append(Path(env_dir).expanduser().resolve())
        candidates.extend([project_root / "configs", Path.cwd() / "configs", package_root / "configs"])

        tried = []
        file_path = Path(filename)

        for base in candidates:
            cfg = file_path if file_path.is_absolute() else (base / filename)
            tried.append(str(cfg))
            if cfg.exists():
                # Set yaml_file before parsing so constructors can re-open it
                self.yaml_file = str(cfg)
                with cfg.open("rt", encoding="utf-8") as f:
                    data = yaml.load(f, Loader=CustomLoader)

                if not isinstance(data, dict):
                    data = {"_content": data}

                data["_meta"] = {
                    "path": str(cfg),
                    "config_dir": str(cfg.parent),
                    "root_dir": str(project_root),
                }
                return data

        raise FileNotFoundError(
            f"YAML configuration file '{filename}' not found. Tried:\n  - " +
            "\n  - ".join(tried)
        )

    # ------------------------------------------------------------ placeholders
    def _split_default(self, group):
        """Split one regex match into (name, token, default value)."""
        if not (self.default_sep and isinstance(group, tuple) and len(group) > 1):
            return group, group, self.default_value

        name = group[0]
        token = ''.join(group)
        for each in group:
            if self.default_sep in each:
                return name, token, each.split(self.default_sep, 1)[1]

        if self.raise_if_na:
            raise ValueError(f'Could not find default value for {name}')
        return name, token, self.default_value

    def _substitute(self, value, resolve):
        """Replace every ``${...}`` in `value` with ``resolve(name, default)``."""
        full_value = value
        for group in self.pattern.findall(value):
            name, token, default = self._split_default(group)
            full_value = full_value.replace(f'${{{token}}}', resolve(name, default))
        return full_value

    def __get_content(self):
        if not self.yaml_file:
            raise RuntimeError("YamlLoader.yaml_file is not set before constructor use.")
        with open(self.yaml_file, 'r', encoding='utf-8') as f:
            return f.read()

    def __load_root(self):
        # Re-parse the current YAML WITHOUT custom tags to avoid recursion
        return yaml.load(self.__get_content(), Loader=IgnoreTagsLoader)

    # ------------------------------------------------------------ constructors
    def constructor_env_variables(self, loader, node):
        """!ENV -> resolve placeholders against the process environment."""
        value = loader.construct_scalar(node)
        if not self.pattern.findall(value):
            return value
        return self._substitute(value, lambda name, default: os.environ.get(name, default))

    def constructor_ref_variables(self, loader, node):
        """!REF -> resolve placeholders against the YAML file itself."""
        root = self.__load_root()
        value = loader.construct_scalar(node)
        if not self.pattern.findall(value):
            return value
        return self._substitute(value, lambda name, default: dotted_lookup(root, name, default))

    def constructor_config_variables(self, loader, node, _config):
        """Resolve placeholders against the provided config mapping."""
        value = loader.construct_scalar(node)
        if not self.pattern.findall(value):
            return value
        return self._substitute(value, lambda name, default: dotted_lookup(_config, name, default))

    def constructor_var_variables(self, loader, node):
        """!VAR -> first resolve as a YAML reference, then as an environment variable."""
        value = loader.construct_scalar(node)
        if not DEFAULT_PATTERN.findall(value):
            return value
        full_value = self.match_ref(value)
        return self.match_env(value, self._config, full_value)

    def constructor_conf_variables(self, loader, node):
        """!CONF -> resolve placeholders against the loaded config."""
        value = loader.construct_scalar(node)
        if not DEFAULT_PATTERN.findall(value):
            return value
        return self.match_conf(value, self._config)

    # ----------------------------------------------------------------- matchers
    def match_env(self, value, _config=None, full_value=None):
        if full_value is not None:
            value = full_value

        def resolve(name, default):
            try:
                match_value = os.environ.get(name, default)
                if match_value == default:
                    # NOTE: still using eval for backward-compat, consider replacing.
                    # `_config` is exposed on purpose: setup.yaml refers to it as ${_config["key"]}.
                    match_value = eval(name, globals(), {'_config': _config, 'self': self})
                return match_value
            except Exception:
                return default

        return self._substitute(value, resolve)

    def match_ref(self, value, full_value=None):
        if full_value is not None:
            value = full_value

        root = self.__load_root()
        return self._substitute(value, lambda name, default: dotted_lookup(root, name, default))

    def match_conf(self, value, _config, full_value=None):
        if full_value is not None:
            value = full_value

        def resolve(name, _default):
            # NOTE: legacy behavior kept (eval). Consider replacing with safe dotted lookup in _config.
            resolved = eval(name, globals(), {'_config': _config, 'self': self})
            return ','.join(resolved) if isinstance(resolved, list) else resolved

        return self._substitute(value, resolve)
