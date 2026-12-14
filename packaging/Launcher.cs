using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
class Launcher {
    [STAThread] static void Main(string[] args) {
        try {
            string root = AppDomain.CurrentDomain.BaseDirectory;
            string mode = Path.GetFileNameWithoutExtension(Application.ExecutablePath).StartsWith("Stop") ? " --stop" : "";
            if (Array.IndexOf(args, "--no-browser") >= 0) mode += " --no-browser";
            var start = new ProcessStartInfo(Path.Combine(root, "runtime", "pythonw.exe"),
                "-I \"" + Path.Combine(root, "launcher.py") + "\"" + mode);
            start.WorkingDirectory = root;
            start.UseShellExecute = false;
            start.CreateNoWindow = true;
            Process.Start(start);
        } catch (Exception e) {
            MessageBox.Show("請先完整解壓縮，再啟動 Aria Studio。\n" + e.Message, "Aria Studio");
        }
    }
}
