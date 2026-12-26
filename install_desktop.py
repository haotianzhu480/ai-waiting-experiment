"""Create only the two shortcuts for this copy; leave other shortcuts alone."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / ".runtime"))
import openpyxl
import local

pythonw = Path(sys.executable).with_name("pythonw.exe")
if not pythonw.is_file():
    raise RuntimeError("pythonw.exe not found")

script = r"""
$ErrorActionPreference = 'Stop'
$desktop = [Environment]::GetFolderPath('Desktop')
$shell = New-Object -ComObject WScript.Shell
foreach($name in @('AI 实验网页','AI 研究者后台')) {
    $link = Join-Path $desktop ($name+'.lnk')
    $sc = $shell.CreateShortcut($link)
    if ((Test-Path -LiteralPath $link) -and $sc.WorkingDirectory -ne $env:STUDY_ROOT) {
        throw "Shortcut name already in use"
    }
    $sc.TargetPath = $env:STUDY_EXE
    $sc.Arguments = '"' + (Join-Path $env:STUDY_ROOT 'desktop.pyw') + '"'
    if ($name -eq 'AI 研究者后台') {
        $sc.Arguments += ' --admin'
        $sc.IconLocation = "$env:SystemRoot\System32\shell32.dll,21"
    } else {
        $sc.IconLocation = "$env:SystemRoot\System32\shell32.dll,220"
    }
    $sc.WorkingDirectory = $env:STUDY_ROOT
    $sc.Save()
    if (!(Test-Path -LiteralPath $link)) { throw 'Shortcut not saved' }
}
"""
subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",script],
               env=dict(os.environ, STUDY_ROOT=str(ROOT), STUDY_EXE=str(pythonw)), check=True)
print("Desktop shortcuts ready.")
