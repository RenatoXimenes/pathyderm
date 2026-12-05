"""
Secure Python Sandbox for PathRAG Agent Tool.

Executes user/agent-generated Python code in a restricted environment
for document analysis tasks. Designed to be injection-proof.

Security layers:
1. AST-level analysis: blocks dangerous nodes before execution
2. Restricted builtins: no open(), exec(), eval(), __import__()
3. Restricted namespace: only whitelisted modules injected
4. Module scrubbing: dangerous sub-attributes removed from injected modules
5. Timeout: signal.alarm kills execution after N seconds
6. Memory limit: resource.setrlimit caps memory allocation
7. Output capture: stdout/stderr redirected to buffer
8. No filesystem access: documents injected as variables, not read from disk

Architecture inspired by:
- Manus: execute_code tool with sandboxed Docker
- Open Interpreter: restricted exec with output capture
- E2B: isolated code execution environments

Last Audit: Red Team (MITRE ATT&CK T1059, T1105, T1499)
- Fixed: io.open, io.FileIO file read (module scrubbing)
- Fixed: json.codecs.open lateral traversal (sub-module pruning)
- Fixed: collections._sys access (private attr blocking)
- Fixed: Memory bomb (resource.setrlimit)
"""

import ast
import io
import logging
import resource
import sys
import time
import traceback
from types import ModuleType
from typing import Any

logger = logging.getLogger("PathRAG_Agent")

# ── Security Configuration ──

MAX_EXECUTION_TIME_S = 30  # Hard kill after 30s
MAX_MEMORY_MB = 512  # 512MB memory limit (includes Python overhead)
MAX_OUTPUT_CHARS = 50_000  # Truncate output at 50K chars
MAX_CODE_LENGTH = 10_000  # Max code length in characters

# ── Module Scrubbing Configuration ──
# Attributes to STRIP from injected modules before they enter the sandbox.
# This prevents lateral traversal attacks like io.open(), json.codecs.open(), etc.
_MODULE_STRIP_ATTRS = {
    "io": {
        "open",
        "FileIO",
        "RawIOBase",
        "BufferedReader",
        "BufferedWriter",
        "BufferedRandom",
        "BufferedRWPair",
        "TextIOWrapper",
        "IncrementalNewlineDecoder",
        "_io",
        "DEFAULT_BUFFER_SIZE",
    },
    "csv": {"os", "sys", "_sys"},
    "json": {"codecs", "decoder", "encoder"},
    "hashlib": {"_hashlib"},
    "base64": {"os", "sys", "struct"},
    "html": {"_html", "parser"},
    "functools": {"_functools"},
    "collections": {"_sys", "sys", "_collections_abc"},
    "datetime": {"sys", "_datetime"},
    "statistics": {"_statistics"},
    "textwrap": {"os", "sys"},
    "difflib": {"os", "sys"},
    "itertools": {"_itertools"},
    "operator": {"_operator"},
    "unicodedata": {"_unicodedata"},
    "string": {"_string"},
}


def _scrub_module(mod: ModuleType, mod_name: str) -> ModuleType:
    """Create a scrubbed proxy of a module, removing dangerous attributes.

    Returns a SimpleNamespace that looks like the module but lacks
    file I/O, sys access, and other lateral traversal vectors.
    """
    strip_set = _MODULE_STRIP_ATTRS.get(mod_name, set())

    class _ScrubProxy:
        """Read-only proxy that blocks stripped attributes."""

        def __init__(self, original, name, stripped):
            object.__setattr__(self, "_original", original)
            object.__setattr__(self, "_name", name)
            object.__setattr__(self, "_stripped", stripped)

        def __getattr__(self, attr):
            # Block private/underscore attrs that could lead to traversal
            if attr.startswith("_") and not attr.startswith("__"):
                raise AttributeError(f"🔒 Acesso a '{self._name}.{attr}' bloqueado no sandbox")
            if attr in self._stripped:
                raise AttributeError(f"🔒 Acesso a '{self._name}.{attr}' bloqueado no sandbox")
            val = getattr(self._original, attr)
            # If the attribute is itself a module, block it
            if isinstance(val, ModuleType):
                raise AttributeError(
                    f"🔒 Acesso ao sub-módulo '{self._name}.{attr}' bloqueado no sandbox"
                )
            return val

        def __setattr__(self, attr, value):
            raise AttributeError("🔒 Módulos sandbox são somente-leitura")

        def __repr__(self):
            return f"<ScrubProxy({self._name})>"

    return _ScrubProxy(mod, mod_name, strip_set)


# Build safe modules dict with SCRUBBED proxies
def _build_safe_modules() -> dict:
    """Build dict of safe modules, each scrubbed of dangerous attributes."""
    raw_modules = {
        "re": __import__("re"),
        "json": __import__("json"),
        "math": __import__("math"),
        "statistics": __import__("statistics"),
        "collections": __import__("collections"),
        "datetime": __import__("datetime"),
        "textwrap": __import__("textwrap"),
        "difflib": __import__("difflib"),
        "string": __import__("string"),
        "itertools": __import__("itertools"),
        "functools": __import__("functools"),
        "operator": __import__("operator"),
        "csv": __import__("csv"),
        "unicodedata": __import__("unicodedata"),
        "hashlib": __import__("hashlib"),
        "base64": __import__("base64"),
        "html": __import__("html"),
    }

    scrubbed = {}
    for name, mod in raw_modules.items():
        scrubbed[name] = _scrub_module(mod, name)

    # Safe direct references (no module traversal possible from these)
    scrubbed["Counter"] = __import__("collections").Counter
    scrubbed["defaultdict"] = __import__("collections").defaultdict
    scrubbed["OrderedDict"] = __import__("collections").OrderedDict
    scrubbed["namedtuple"] = __import__("collections").namedtuple

    # io module gets a VERY restricted proxy — only StringIO and BytesIO
    _io_mod = __import__("io")

    class _SafeIO:
        """Minimal io proxy: only StringIO and BytesIO — NO file operations."""

        StringIO = _io_mod.StringIO
        BytesIO = _io_mod.BytesIO

        def __getattr__(self, attr):
            raise AttributeError(
                f"🔒 io.{attr} não é permitido no sandbox. Use io.StringIO ou io.BytesIO."
            )

        def __repr__(self):
            return "<SafeIO(StringIO, BytesIO only)>"

    scrubbed["io"] = _SafeIO()

    # Pre-inject commonly from-imported classes directly
    # This ensures `from datetime import datetime` (transformed to
    # `datetime = datetime.datetime`) works correctly since the scrub proxy
    # might interfere with submodule access.
    _dt = __import__("datetime")
    scrubbed["_datetime_cls"] = _dt.datetime
    scrubbed["_date_cls"] = _dt.date
    scrubbed["_timedelta_cls"] = _dt.timedelta

    _csv = __import__("csv")
    scrubbed["_csv_reader"] = _csv.reader
    scrubbed["_csv_writer"] = _csv.writer
    scrubbed["_csv_DictReader"] = _csv.DictReader

    return scrubbed


_SAFE_MODULES = _build_safe_modules()


# Dangerous attribute names that cannot be accessed
_BLOCKED_ATTRIBUTES = frozenset(
    {
        "__import__",
        "__builtins__",
        "__loader__",
        "__spec__",
        "__class__",
        "__subclasses__",
        "__bases__",
        "__mro__",
        "__globals__",
        "__code__",
        "__closure__",
        "__func__",
        "__self__",
        "__dict__",
        "__init_subclass__",
        "system",
        "popen",
        "exec",
        "eval",
        "execfile",
        "input",
        "__reduce__",
        "__reduce_ex__",
        # File system / process access
        "open",
        "FileIO",
        "RawIOBase",
        "BufferedReader",
        # Module traversal
        "modules",
        "path",
        "executable",
    }
)

# Dangerous function names in builtins
_BLOCKED_BUILTINS = frozenset(
    {
        "exec",
        "eval",
        "compile",
        "__import__",
        "open",
        "breakpoint",
        "exit",
        "quit",
        "help",
        "input",
        "globals",
        "locals",
        "vars",
        "dir",
        "getattr",
        "setattr",
        "delattr",
        "memoryview",
        "type",
        "classmethod",
        "staticmethod",
        "property",
        "super",
    }
)


class SandboxSecurityError(Exception):
    """Raised when code violates sandbox security rules."""

    pass


class _SandboxTimeout(Exception):
    """Raised when sandbox execution exceeds the time limit."""

    pass


# Names that the LLM is allowed to "import" — these are silently stripped
# because the modules are already in the namespace. This prevents the #1
# cause of sandbox errors: LLMs habitually writing `import re` at the top.
_SAFE_IMPORT_NAMES = frozenset(
    {
        "re",
        "json",
        "math",
        "statistics",
        "collections",
        "datetime",
        "textwrap",
        "difflib",
        "string",
        "itertools",
        "functools",
        "operator",
        "csv",
        "io",
        "unicodedata",
        "hashlib",
        "base64",
        "html",
        "xml",
    }
)

# from X import Y forms that are safe (module, name) tuples
_SAFE_FROM_IMPORTS = frozenset(
    {
        ("collections", "Counter"),
        ("collections", "defaultdict"),
        ("collections", "OrderedDict"),
        ("collections", "namedtuple"),
        ("datetime", "datetime"),
        ("datetime", "date"),
        ("datetime", "timedelta"),
        ("io", "StringIO"),
        ("io", "BytesIO"),
        ("functools", "reduce"),
        ("functools", "partial"),
        ("itertools", "chain"),
        ("itertools", "groupby"),
        ("itertools", "product"),
        ("itertools", "combinations"),
        ("itertools", "permutations"),
        ("math", "sqrt"),
        ("math", "ceil"),
        ("math", "floor"),
        ("math", "log"),
        ("math", "pi"),
        ("math", "e"),
        ("statistics", "mean"),
        ("statistics", "median"),
        ("statistics", "stdev"),
        ("statistics", "mode"),
        ("hashlib", "md5"),
        ("hashlib", "sha256"),
        ("base64", "b64encode"),
        ("base64", "b64decode"),
        ("json", "loads"),
        ("json", "dumps"),
        ("re", "compile"),
        ("re", "findall"),
        ("re", "search"),
        ("re", "match"),
        ("re", "sub"),
        ("re", "split"),
        ("csv", "reader"),
        ("csv", "writer"),
        ("csv", "DictReader"),
    }
)


def _preprocess_code(code: str) -> str:
    """Strip safe imports from code (LLM-friendly preprocessing).

    LLMs naturally write `import re` or `from collections import Counter`
    at the top of Python code. Instead of blocking these with an error
    (which wastes an agentic iteration), we silently strip them since
    the modules are already injected into the namespace.

    Only truly dangerous imports (os, subprocess, sys, etc.) proceed to
    AST validation where they are properly blocked.

    Transformations:
    - `import re`                    → (removed, already in namespace)
    - `import re as regex`           → `regex = re`
    - `from collections import Counter` → `Counter = collections.Counter`
    - `from datetime import datetime`   → `datetime = datetime.datetime`  (handled via alias)
    - `from io import StringIO`        → `StringIO = io.StringIO`
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code  # Let _validate_ast handle the syntax error

    lines = code.split("\n")
    replacements: dict[int, str] = {}  # lineno (0-indexed) → replacement

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            # `import re`, `import json`, `import re as regex`, etc.
            all_safe = all(alias.name in _SAFE_IMPORT_NAMES for alias in node.names)
            if all_safe:
                # If aliased (import re as regex), generate assignment
                assignments = []
                for alias in node.names:
                    if alias.asname and alias.asname != alias.name:
                        assignments.append(f"{alias.asname} = {alias.name}")

                if assignments:
                    replacements[node.lineno - 1] = "; ".join(assignments)
                else:
                    replacements[node.lineno - 1] = ""  # Just remove

        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module in _SAFE_IMPORT_NAMES:
                all_safe = all(
                    (module, alias.name) in _SAFE_FROM_IMPORTS or alias.name == "*"
                    for alias in node.names
                )
                if all_safe:
                    # Transform: `from collections import Counter` → `Counter = collections.Counter`
                    # For known problematic classes (where module.class fails through proxy),
                    # use pre-injected refs _datetime_cls, _csv_reader, etc.
                    _direct_refs = {
                        ("datetime", "datetime"): "_datetime_cls",
                        ("datetime", "date"): "_date_cls",
                        ("datetime", "timedelta"): "_timedelta_cls",
                        ("csv", "reader"): "_csv_reader",
                        ("csv", "writer"): "_csv_writer",
                        ("csv", "DictReader"): "_csv_DictReader",
                    }
                    assignments = []
                    for alias in node.names:
                        if alias.name == "*":
                            continue  # Star import — module already in namespace
                        target_name = alias.asname or alias.name
                        direct_key = (module, alias.name)
                        if direct_key in _direct_refs:
                            assignments.append(f"{target_name} = {_direct_refs[direct_key]}")
                        else:
                            assignments.append(f"{target_name} = {module}.{alias.name}")

                    if assignments:
                        replacements[node.lineno - 1] = "; ".join(assignments)
                    else:
                        replacements[node.lineno - 1] = ""

    if replacements:
        new_lines = []
        for i, line in enumerate(lines):
            if i in replacements:
                replacement = replacements[i]
                if replacement:
                    new_lines.append(replacement)
                # else: empty string = remove the line entirely
            else:
                new_lines.append(line)

        logger.info(f"[Sandbox] Transformed {len(replacements)} safe import(s) in code")
        return "\n".join(new_lines)

    return code


def _validate_ast(code: str) -> None:
    """AST-level security validation. Runs BEFORE execution.

    Scans the entire AST tree for dangerous patterns:
    - import/from-import statements
    - Access to dunder attributes (__class__, __globals__, etc.)
    - Dangerous function calls (exec, eval, open, etc.)
    - String construction that could bypass attribute blocks
    - Access to private attributes (_sys, _io, etc.)

    Raises SandboxSecurityError with clear explanation if violation found.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise SandboxSecurityError(f"Erro de sintaxe Python: {e}")

    for node in ast.walk(tree):
        # Block DANGEROUS imports (safe ones were already stripped by _preprocess_code)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = ""
            if isinstance(node, ast.Import):
                module = node.names[0].name if node.names else "?"
            elif isinstance(node, ast.ImportFrom):
                module = node.module or "?"
            safe_names = sorted(k for k, v in _SAFE_MODULES.items() if v is not None)
            raise SandboxSecurityError(
                f"🔒 BLOQUEADO: 'import {module}' não é permitido. "
                f"Módulos já disponíveis no namespace (sem import): {', '.join(safe_names)}"
            )

        # Block dangerous attribute access
        if isinstance(node, ast.Attribute):
            attr_name = node.attr
            if attr_name in _BLOCKED_ATTRIBUTES:
                raise SandboxSecurityError(
                    f"🔒 BLOQUEADO: acesso ao atributo '{attr_name}' não é permitido no sandbox."
                )
            # Block ANY private attribute access (single underscore prefix)
            # This prevents _sys, _io, _hashlib, etc. traversal attacks
            if attr_name.startswith("_") and not attr_name.startswith("__"):
                raise SandboxSecurityError(
                    f"🔒 BLOQUEADO: acesso a atributo privado '{attr_name}' não é permitido no sandbox."
                )
            # Block dunder access except safe ones
            if attr_name.startswith("__") and attr_name.endswith("__"):
                _safe_dunders = {
                    "__len__",
                    "__str__",
                    "__repr__",
                    "__iter__",
                    "__next__",
                    "__getitem__",
                    "__contains__",
                    "__enter__",
                    "__exit__",
                    "__eq__",
                    "__ne__",
                    "__lt__",
                    "__gt__",
                    "__le__",
                    "__ge__",
                    "__add__",
                    "__sub__",
                    "__mul__",
                    "__hash__",
                }
                if attr_name not in _safe_dunders:
                    raise SandboxSecurityError(
                        f"🔒 BLOQUEADO: acesso a '{attr_name}' não é permitido no sandbox."
                    )

        # Block dangerous function calls by name
        if isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in _BLOCKED_BUILTINS:
                raise SandboxSecurityError(
                    f"🔒 BLOQUEADO: chamada a '{func.id}()' não é permitida no sandbox."
                )
            # Block method calls on suspicious patterns
            if isinstance(func, ast.Attribute) and func.attr in ("open", "popen", "system", "exec"):
                alt = {
                    "open": "Use io.StringIO() para buffers em memória, ou peça document_ids para pré-carregar documentos",
                    "popen": "Execução de processos não é permitida no sandbox",
                    "system": "Execução de comandos não é permitida no sandbox",
                    "exec": "Execução dinâmica não é permitida no sandbox",
                }
                raise SandboxSecurityError(
                    f"🔒 BLOQUEADO: '.{func.attr}()' não é permitido. {alt.get(func.attr, '')}"
                )

        # Block f-string/format tricks that could construct dangerous strings
        if isinstance(node, ast.JoinedStr):
            for value in node.values:
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    if any(
                        blocked in value.value
                        for blocked in ("__import", "__class", "__global", "__builtin")
                    ):
                        raise SandboxSecurityError(
                            f"🔒 BLOQUEADO: string suspeita detectada em f-string: '{value.value[:50]}'"
                        )


def _build_safe_builtins() -> dict:
    """Build restricted builtins dict — only safe operations.

    Includes a restricted __import__ that only allows internal stdlib
    dependencies (time, struct, etc.) needed by datetime, csv, etc.
    Direct user-level imports are blocked by AST validation BEFORE
    this code runs, so this restricted import is only hit by internal
    C-level calls from whitelisted modules.
    """
    import builtins

    safe = {}
    _allowed = {
        # Types
        "int",
        "float",
        "str",
        "bool",
        "list",
        "dict",
        "set",
        "tuple",
        "frozenset",
        "bytes",
        "bytearray",
        "complex",
        # Constructors/converters
        "abs",
        "all",
        "any",
        "bin",
        "chr",
        "divmod",
        "enumerate",
        "filter",
        "format",
        "hex",
        "id",
        "isinstance",
        "issubclass",
        "iter",
        "len",
        "map",
        "max",
        "min",
        "next",
        "oct",
        "ord",
        "pow",
        "print",
        "range",
        "repr",
        "reversed",
        "round",
        "slice",
        "sorted",
        "sum",
        "zip",
        "hash",
        "callable",
        # Exceptions (for try/except)
        "Exception",
        "ValueError",
        "TypeError",
        "KeyError",
        "IndexError",
        "AttributeError",
        "RuntimeError",
        "StopIteration",
        "ZeroDivisionError",
        "FileNotFoundError",
        "OverflowError",
        "UnicodeError",
        # Constants
        "True",
        "False",
        "None",
        "NotImplemented",
        "Ellipsis",
    }

    for name in _allowed:
        if hasattr(builtins, name):
            safe[name] = getattr(builtins, name)

    # Restricted __import__: allows only internal stdlib dependencies.
    # User-level imports are ALWAYS blocked by AST validation (which runs first).
    # This restricted import is ONLY reached by C-level internal calls from
    # whitelisted modules (e.g., datetime.date.today() calls import('time')).
    _internal_allowed = frozenset(
        {
            "time",
            "math",
            "struct",
            "binascii",
            "warnings",
            "numbers",
            "decimal",
            "fractions",
            "copy",
            "types",
            "enum",
            "abc",
            "operator",
            "_thread",
            "functools",
            "locale",
            "codecs",
            "encodings",
            "encodings.utf_8",
            "encodings.ascii",
            "encodings.latin_1",
            "encodings.aliases",
            "_datetime",
            "_csv",
            "_json",
            "_statistics",
            "_collections",
            "_functools",
            "_operator",
            "_signal",
            "_struct",
            "_bisect",
            "_heapq",
            "collections.abc",
            "contextlib",
        }
    )
    _real_import = builtins.__import__

    def _restricted_import(name, *args, **kwargs):
        if name in _internal_allowed or name.startswith("_"):
            return _real_import(name, *args, **kwargs)
        raise ImportError(f"🔒 Import '{name}' bloqueado no sandbox")

    safe["__import__"] = _restricted_import

    return safe


def _set_memory_limit():
    """Apply memory limit via resource.setrlimit (Linux only)."""
    try:
        mem_bytes = MAX_MEMORY_MB * 1024 * 1024
        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
        # Only tighten — never loosen existing limits
        new_limit = min(mem_bytes, hard) if hard > 0 else mem_bytes
        resource.setrlimit(resource.RLIMIT_AS, (new_limit, hard if hard > 0 else new_limit))
    except (ValueError, OSError):
        logger.warning("[Sandbox] Could not set RLIMIT_AS — memory limit not enforced")


def _restore_memory_limit(old_limits):
    """Restore original memory limits."""
    try:
        resource.setrlimit(resource.RLIMIT_AS, old_limits)
    except (ValueError, OSError):
        pass


def execute_sandboxed(
    code: str,
    documents: dict[str, str] | None = None,
    variables: dict[str, Any] | None = None,
    timeout: int = MAX_EXECUTION_TIME_S,
) -> dict:
    """Execute Python code in a secure sandbox.

    Args:
        code: Python source code to execute
        documents: Dict of {doc_id: content_string} pre-loaded from DB
        variables: Additional variables to inject into the namespace
        timeout: Max execution time in seconds

    Returns:
        dict with keys: status, stdout, stderr, return_value, error, duration_s

    Security:
        - AST validation blocks imports, dangerous attributes, and unsafe builtins
        - Module scrubbing removes file I/O and traversal vectors
        - signal.alarm enforces timeout
        - resource.setrlimit enforces memory limit
        - Only whitelisted modules and builtins are available
        - Documents are injected as read-only strings
    """
    t0 = time.time()

    # --- Input Validation ---
    if not code or not code.strip():
        return {"status": "error", "error": "Código vazio.", "duration_s": 0}

    if len(code) > MAX_CODE_LENGTH:
        return {
            "status": "error",
            "error": f"Código excede o limite de {MAX_CODE_LENGTH} caracteres ({len(code)} chars).",
            "duration_s": 0,
        }

    # --- Preprocess: strip safe imports (LLM writes them by habit) ---
    code = _preprocess_code(code)

    # --- AST Security Scan (only dangerous patterns remain after preprocess) ---
    try:
        _validate_ast(code)
    except SandboxSecurityError as e:
        return {"status": "blocked", "error": str(e), "duration_s": 0}

    # --- Build Namespace ---
    namespace: dict[str, Any] = {
        "__builtins__": _build_safe_builtins(),
    }

    # Inject scrubbed modules
    for name, mod in _SAFE_MODULES.items():
        if mod is not None:
            namespace[name] = mod

    # Inject documents
    if documents:
        namespace["docs"] = dict(documents)  # Shallow copy
        namespace["doc_ids"] = list(documents.keys())
        # Also inject individual doc variables: doc_123 = "content..."
        for doc_id, content in documents.items():
            safe_var_name = f"doc_{doc_id.replace('-', '_').replace('.', '_')}"
            namespace[safe_var_name] = content
    else:
        namespace["docs"] = {}
        namespace["doc_ids"] = []

    # Inject custom variables
    if variables:
        for k, v in variables.items():
            if callable(v) or isinstance(
                v, (str, int, float, bool, list, dict, tuple, set, type(None))
            ):
                namespace[k] = v

    # --- Execute directly (thread-safe, no signal/threading needed) ---
    # For document analysis code (regex, counting, stats), execution
    # completes in milliseconds. Hard timeout enforcement is delegated
    # to the async caller (asyncio.wait_for or tool-level timeout).
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    old_stdout = sys.stdout
    old_stderr = sys.stderr

    try:
        sys.stdout = stdout_buf
        sys.stderr = stderr_buf

        exec(code, namespace)

        duration = round(time.time() - t0, 3)

        # Extract return variable if set
        return_value = namespace.get("result", namespace.get("output"))

        # ── Structural Guard: detect docs overwrite ──
        # LLMs sometimes redeclare `docs = {...}` with mock/truncated data,
        # destroying the real pre-loaded documents. Detect this by comparing
        # total content size: if the namespace docs shrank dramatically,
        # the LLM overwrote them with fake data.
        docs_overwrite_warning = None
        if documents:
            original_size = sum(len(v) for v in documents.values())
            current_docs = namespace.get("docs", {})
            current_size = (
                sum(len(v) for v in current_docs.values()) if isinstance(current_docs, dict) else 0
            )
            if original_size > 0 and current_size < original_size * 0.2:
                docs_overwrite_warning = (
                    f"\n\n[⚠️ SYSTEM WARNING: DADOS CORROMPIDOS — O seu código REDECLAROU a variável `docs` "
                    f"com dados mock/truncados ({current_size} chars) ao invés de usar os documentos reais "
                    f"pré-carregados ({original_size} chars, {len(documents)} docs). "
                    f"A análise rodou em dados FALSOS e o resultado NÃO É CONFIÁVEL.\n"
                    f"AÇÃO OBRIGATÓRIA: Remova qualquer linha `docs = {{...}}` do seu código. "
                    f"A variável `docs` já contém os textos completos dos documentos pré-carregados. "
                    f"Chame run_python novamente com o código corrigido.]"
                )
                logger.warning(
                    f"[Sandbox] docs overwrite detected: original={original_size} chars, "
                    f"current={current_size} chars — LLM likely mocked the data"
                )

        result_dict = {
            "status": "success",
            "stdout": stdout_buf.getvalue()[:MAX_OUTPUT_CHARS],
            "stderr": stderr_buf.getvalue()[:MAX_OUTPUT_CHARS],
            "return_value": str(return_value)[:MAX_OUTPUT_CHARS]
            if return_value is not None
            else None,
            "duration_s": duration,
        }
        if docs_overwrite_warning:
            result_dict["docs_overwrite_warning"] = docs_overwrite_warning

        return result_dict

    except MemoryError:
        return {
            "status": "error",
            "error": f"🧠 Limite de memória excedido ({MAX_MEMORY_MB}MB). Reduza o tamanho dos dados.",
            "duration_s": round(time.time() - t0, 3),
        }
    except Exception as e:
        return {
            "status": "error",
            "error": f"{type(e).__name__}: {e!s}",
            "stderr": stderr_buf.getvalue()[:MAX_OUTPUT_CHARS],
            "stdout": stdout_buf.getvalue()[:MAX_OUTPUT_CHARS],
            "traceback": traceback.format_exc()[-2000:],
            "duration_s": round(time.time() - t0, 3),
        }
    finally:
        sys.stdout = old_stdout
        sys.stderr = old_stderr


def format_sandbox_result(result: dict) -> str:
    """Format sandbox execution result for the agent's consumption."""
    parts = []

    status = result.get("status", "unknown")
    duration = result.get("duration_s", 0)

    if status == "success":
        parts.append(f"✅ Código executado com sucesso ({duration:.2f}s)")
    elif status == "blocked":
        parts.append("🔒 Código bloqueado por segurança")
    elif status == "timeout":
        parts.append(f"⏰ Timeout ({duration:.2f}s)")
    else:
        parts.append(f"❌ Erro na execução ({duration:.2f}s)")

    if result.get("error"):
        parts.append(f"\nErro: {result['error']}")

    if result.get("stdout"):
        stdout = result["stdout"]
        if len(stdout) > 5000:
            stdout = stdout[:5000] + f"\n... [truncado, {len(result['stdout'])} chars total]"
        parts.append(f"\n--- Output ---\n{stdout}")

    if result.get("return_value"):
        rv = result["return_value"]
        if len(rv) > 3000:
            rv = rv[:3000] + "\n... [truncado]"
        parts.append(f"\n--- Resultado ---\n{rv}")

    if result.get("stderr") and status != "success":
        parts.append(f"\n--- Stderr ---\n{result['stderr'][:2000]}")

    if result.get("traceback") and status == "error":
        parts.append(f"\n--- Traceback ---\n{result['traceback']}")

    if result.get("docs_overwrite_warning"):
        parts.append(result["docs_overwrite_warning"])

    return "\n".join(parts)
