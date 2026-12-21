# Build on a clean Windows x64 runner with Python 3.12 and Tk.
$ErrorActionPreference = "Stop"
$env:PYTHONNOUSERSITE = "1"
$env:YOLO_AUTOINSTALL = "false"
$dst = Join-Path $PWD "dist\WatchX"
$rt = Join-Path $dst "runtime"
New-Item -ItemType Directory -Path $rt -Force | Out-Null
$base = python -c "import sys; print(sys.base_prefix)"
robocopy $base $rt /E /XD __pycache__ test tests Scripts Doc Tools /NFL /NDL /NJH /NJS /NP
if ($LASTEXITCODE -gt 7) { throw "Could not copy Python" }
$python = Join-Path $rt "python.exe"
& $python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch torchvision
if ($LASTEXITCODE) { throw "CPU torch install failed" }
& $python -m pip install --no-cache-dir ultralytics lap "fast-plate-ocr[onnx]==1.1.0" Pillow
if ($LASTEXITCODE) { throw "AI dependencies failed" }
& $python -m pip freeze | Set-Content "$dst\versions.txt"
Copy-Item watchx_*.py, dashboard.py, plate_ocr.py, *.pt, WatchX_Logo.*, README.md -Destination $dst
$src = @'
using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
public class WatchX {
    [STAThread] public static int Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        try {
            var p = new ProcessStartInfo(Path.Combine(root,"runtime","python.exe"),
                "-s watchx_desktop.py");
            p.WorkingDirectory = root;
            p.UseShellExecute = false;
            p.CreateNoWindow = true;
            p.EnvironmentVariables.Remove("PYTHONHOME");
            p.EnvironmentVariables.Remove("PYTHONPATH");
            p.EnvironmentVariables["PYTHONNOUSERSITE"]="1";
            p.EnvironmentVariables["YOLO_AUTOINSTALL"]="false";
            var child = Process.Start(p);
            child.WaitForExit();
            if (child.ExitCode!=0) throw new Exception("Launch failed. Run runtime\\python.exe watchx_desktop.py for details.");
            return 0;
        } catch(Exception e) {
            if (Environment.GetEnvironmentVariable("CI")!="true") MessageBox.Show(e.Message,"WatchX");
            return 1;
        }
    }
}
'@
$src | Set-Content "WatchX.cs" -Encoding ASCII
& "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:winexe /reference:System.Windows.Forms.dll "/out:$dst\WatchX.exe" WatchX.cs
if ($LASTEXITCODE) { throw "Launcher compile failed" }
Push-Location $dst
try {
    & $python -c "import tkinter as tk, watchx_desktop, dashboard, torch, torchvision, lap, onnxruntime, fast_plate_ocr; from ultralytics import YOLO; import numpy as np; root=tk.Tk(); root.update(); root.destroy(); f=np.zeros((320,320,3),dtype=np.uint8); [YOLO(n).predict(f,imgsz=320,verbose=False) for n in ('yolo11n.pt','license_plate_detector.pt')];print('Tk and both detectors OK')"
    if ($LASTEXITCODE) { throw "Runtime smoke failed" }
    $env:WATCHX_STARTUP_CHECK = "1"
    $proc = Start-Process -FilePath ".\WatchX.exe" -PassThru -Wait
    if ($proc.ExitCode -ne 0) { throw "Login startup failed" }
    Remove-Item Env:WATCHX_STARTUP_CHECK
} finally { Pop-Location }
# Package only code and bundled runtime, never runner data.
if (Test-Path "$dst\watchx_data") { Remove-Item "$dst\watchx_data" -Recurse -Force }
& 7z a -tzip -mx=1 WatchX-Windows-x64.zip .\dist\WatchX | Out-Null
if ($LASTEXITCODE) { throw "ZIP creation failed" }
Get-FileHash WatchX-Windows-x64.zip
