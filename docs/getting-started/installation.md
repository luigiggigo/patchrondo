# Install from source

Use Git and Python 3.11 or newer. For a first look you can skip installation and [use the sample dashboard](quickstart.md).

```bash
git clone https://github.com/luigiggigo/patchrondo.git
cd patchrondo
```

## Linux, macOS or WSL2

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
patchrondo --help
```

## Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m patchrondo --help
```

Use the same interpreter for every command. With a virtual environment active, `patchrondo` opens the dashboard. For a source checkout with Bash, `./init.sh` prepares the environment and checks CLI availability, then `./main.sh` opens the dashboard. Read [provider status](../STATUS.md) before setting up agents.

Next, [prepare your first task](first-task.md).
