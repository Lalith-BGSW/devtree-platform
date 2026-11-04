from pathlib import Path

root = Path(SPECPATH).parents[1]
backend = root / "backend"
frontend = root / "frontend" / "dist"
if not (frontend / "index.html").is_file():
    raise SystemExit("Build the frontend first: npm --prefix frontend run build")

datas = [(str(frontend), "frontend/dist"),
         (str(backend / "app" / "templates"), "app/templates"),
         (str(backend / ".env.example"), "backend")]
datas.extend((str(profile), "app") for profile in sorted((backend / "app").glob("*.json")))

analysis = Analysis(
    [str(root / "packaging" / "windows" / "launcher.py")],
    pathex=[str(backend), str(backend / "tool")],
    binaries=[],
    datas=datas,
    hiddenimports=["uvicorn.logging", "uvicorn.loops.asyncio", "uvicorn.protocols.http.h11_impl",
                   "uvicorn.lifespan.on"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["sentence_transformers", "torch", "numpy", "tkinter", "pytest", "httpx"],
    noarchive=False,
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="DevtreePlatform",
    debug=False,
    strip=False,
    upx=False,
    console=True,
)
distribution = COLLECT(executable, analysis.binaries, analysis.datas,
                       strip=False, upx=False, name="DevtreePlatform")