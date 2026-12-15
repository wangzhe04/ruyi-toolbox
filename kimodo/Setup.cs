// Compile with the Windows .NET Framework 4.x csc compiler. See package.py.
using System;
using System.IO;
using System.IO.Compression;
using System.Diagnostics;
using System.Security.Cryptography;

class Setup {
    const string Expected = "ARCHIVE_SHA256";
    static string Digest(string path) {
        using (var stream = File.OpenRead(path))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "");
    }

    static void Install() {
        var here = AppDomain.CurrentDomain.BaseDirectory;
        string archive = Path.Combine(here, "Motion.zip");
        string root = Path.Combine(here, "RuyiMotion");
        string temp = root + ".installing";
        if (root.Length > 70)
            throw new Exception("请把安装包移到较短的路径，例如 D:\\MotionKit 后重试。");
        if (Directory.Exists(root) || Directory.Exists(temp))
            throw new Exception("安装目录已存在。请用 RuyiMotion 内的 Register.cmd 重新登记，或把安装包移到新的空目录。");
        Console.WriteLine("如意动作引擎  |  Ruyi Motion Engine 1.1  |  Built with Meta Llama 3");
        Console.WriteLine("仅供已授权用户在本机使用。SMPL-X 权重限非商业内部科研。");
        Console.WriteLine("1/3  正在校验离线包，请稍候……");
        if (!Digest(archive).Equals(Expected, StringComparison.OrdinalIgnoreCase))
            throw new IOException("Motion.zip 校验失败，请检查复制是否完整。");
        using (var zip = ZipFile.OpenRead(archive)) {
            long bytes = 0;
            foreach (var e in zip.Entries) bytes += e.Length;
            if (new DriveInfo(Path.GetPathRoot(root)).AvailableFreeSpace < bytes + 1073741824L)
                throw new IOException("磁盘空间不足，需要约 " + (bytes / 1073741824 + 2) + " GiB 可用空间。");
            Console.WriteLine("2/3  正在安装至 " + root);
            string prefix = temp + Path.DirectorySeparatorChar;
            long total = 0;
            int last = -1;
            foreach (var e in zip.Entries) {
                var dest = Path.GetFullPath(Path.Combine(temp, e.FullName));
                if (!dest.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) throw new IOException("Invalid entry");
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                e.ExtractToFile(dest);
                total += e.Length;
                int percent = (int)(100 * total / bytes);
                if (percent >= last + 5 || percent == 100) {
                    Console.Write("\r{0,3}%   ", percent);
                    last = percent;
                }
            }
        }
        Directory.Move(temp, root);
        Console.WriteLine("\n3/3  本地自检和如意组件登记");
        var psi = new ProcessStartInfo(Path.Combine(root, @"runtime\python.exe"), "-I -X utf8 install.py register");
        psi.WorkingDirectory = root;
        psi.UseShellExecute = false;
        using (var p = Process.Start(psi)) {
            p.WaitForExit();
            if (p.ExitCode != 0) throw new Exception("自检或登记失败。修复后请运行 Register.cmd。");
        }
        Console.WriteLine("安装完成。请重启如意工作台并选择如意动作引擎。时间轴编辑器请运行 Editor.cmd。");
    }
    static int Main(string[] args) {
        int result = 0;
        try { Install(); }
        catch (Exception ex) { Console.Error.WriteLine(ex.Message); result = 1; }
        if (Array.IndexOf(args, "--quiet") < 0 && !Console.IsInputRedirected) {
            Console.WriteLine("按任意键退出");
            Console.ReadKey(true);
        }
        return result;
    }
}
