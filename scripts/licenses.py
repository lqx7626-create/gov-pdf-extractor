import sys
from pathlib import Path
from importlib.metadata import distributions
from shutil import copyfile

dst=Path(sys.argv[1])/"licenses"
dst.mkdir(exist_ok=True)
for name in ("LICENSE","NOTICE.md"):
    copyfile(name,dst.parent/name)
copyfile(Path(sys.base_prefix)/"LICENSE.txt",dst/"Python.txt")
for dist in distributions():
    for f in dist.files or []:
        if f.name.lower().startswith(("license","licence","copying","notice")) and f.suffix.lower() in ("",".txt",".rst",".md",".python"):
            copyfile(dist.locate_file(f),dst/(dist.name+"-"+dist.version+"-"+f.name))
for module in ["react","react-dom","scheduler","fflate"]:
    source=Path("frontend/node_modules")/module/"LICENSE"
    if source.exists():
        copyfile(source,dst/(module+".txt"))

