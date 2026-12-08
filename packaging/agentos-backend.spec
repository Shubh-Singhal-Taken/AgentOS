# PyInstaller spec: the AgentOS backend as a one-folder build (fast start, no unpacking to %TEMP% on each launch).
# Build from the repository root with:  npm --prefix app run pack:backend
# Output: packaging/dist/agentos-backend/agentos-backend.exe, copied into the installer by electron-builder.
from pathlib import Path

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
BACKEND = ROOT / "backend"

# Imported lazily or through entry points, so static analysis alone can miss them.
hidden = [
    *collect_submodules("agentos"),
    *collect_submodules("uvicorn"),
    *collect_submodules("keyring.backends"),
    "langchain_google_genai",
    "langchain_groq",
    "langchain_ollama",
    "langchain_openai",
    "win32timezone",
]
# Packages that read their own installed metadata at run time.
metadata = []
for dist in ("keyring", "langchain-core", "langchain-google-genai", "langchain-groq", "langchain-ollama",
             "langchain-openai", "fastembed", "onnxruntime", "huggingface-hub", "tokenizers",
             "google-genai", "groq", "ollama", "pydantic", "fastapi", "uvicorn", "httpx", "pypdf", "python-docx"):
    try:
        metadata += copy_metadata(dist)
    except Exception:  # a package that is not installed is reported by --self-check instead
        pass

a = Analysis(
    [str(ROOT / "packaging" / "backend_entry.py")],
    pathex=[str(BACKEND)],
    binaries=collect_dynamic_libs("sqlite_vec") + collect_dynamic_libs("onnxruntime"),
    datas=metadata,
    hiddenimports=hidden,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "PyInstaller"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="agentos-backend",
    console=True,  # stdout/stderr are read by the Electron main process, which starts it with a hidden window
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="agentos-backend")
