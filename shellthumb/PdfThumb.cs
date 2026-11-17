// エクスプローラー用のサムネイル ハンドラー（PDF の1ページ目 + 右下にページ数）。
// PDF の描画はしない: PDF1.exe --thumbnail 入力.pdf 出力.png 大きさ を呼んで1ページ目の画像をもらい、
// ページ数のバッジをここで描く。ビルドは shellthumb\build.bat（.NET Framework 付属の csc.exe を使う）。
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using Microsoft.Win32;

[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]

namespace PdfThumb
{
    [ComImport, Guid("b824b49d-22ac-4161-ac8a-9916e8fa3f7f"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IInitializeWithStream
    {
        void Initialize(IStream pstream, uint grfMode);
    }

    [ComImport, Guid("e357fccd-a995-4576-b01f-234630154e96"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    public interface IThumbnailProvider
    {
        void GetThumbnail(uint cx, out IntPtr phbmp, out uint pdwAlpha);
    }

    [ComVisible(true), Guid("6B3A1F52-8D0C-4E7A-9C41-5A2E7D90B3C8"), ClassInterface(ClassInterfaceType.None)]
    public class Provider : IInitializeWithStream, IThumbnailProvider
    {
        const string ClsidKey = @"Software\Classes\CLSID\{6B3A1F52-8D0C-4E7A-9C41-5A2E7D90B3C8}";
        const int E_FAIL = unchecked((int)0x80004005);

        // テスト用: 設定すると、登録情報（レジストリ）の代わりに使う
        public static string ExeOverride;
        public static string ArgsOverride;

        string pdfPath;

        public void Initialize(IStream pstream, uint grfMode)
        {
            Cleanup();
            string path = Path.Combine(Path.GetTempPath(), "pdf1thumb_" + Guid.NewGuid().ToString("N") + ".pdf");
            byte[] buf = new byte[1 << 16];
            IntPtr pRead = Marshal.AllocCoTaskMem(4);
            try
            {
                using (FileStream fs = new FileStream(path, FileMode.Create, FileAccess.Write))
                {
                    while (true)
                    {
                        pstream.Read(buf, buf.Length, pRead);
                        int n = Marshal.ReadInt32(pRead);
                        if (n <= 0) break;
                        fs.Write(buf, 0, n);
                    }
                }
            }
            catch
            {
                try { File.Delete(path); } catch { }
                throw new COMException("read failed", E_FAIL);
            }
            finally { Marshal.FreeCoTaskMem(pRead); }
            pdfPath = path;
        }

        public void GetThumbnail(uint cx, out IntPtr phbmp, out uint pdwAlpha)
        {
            phbmp = IntPtr.Zero;
            pdwAlpha = 1; // WTSAT_RGB（不透明）
            if (pdfPath == null) throw new COMException("no stream", E_FAIL);
            string png = Path.Combine(Path.GetTempPath(), "pdf1thumb_" + Guid.NewGuid().ToString("N") + ".png");
            string cnt = png + ".n";
            try
            {
                int size = (int)Math.Max(16, Math.Min(cx, 1024));
                if (!Render(pdfPath, png, size)) throw new COMException("render failed", E_FAIL);
                int pages = 0;
                try { int.TryParse(File.ReadAllText(cnt).Trim(), out pages); } catch { }
                using (Bitmap bmp = Compose(png, pages))
                {
                    phbmp = bmp.GetHbitmap();
                }
            }
            catch (COMException) { throw; }
            catch { throw new COMException("failed", E_FAIL); }
            finally
            {
                try { File.Delete(png); } catch { }
                try { File.Delete(cnt); } catch { }
                Cleanup();
            }
        }

        ~Provider() { Cleanup(); }

        void Cleanup()
        {
            if (pdfPath != null)
            {
                try { File.Delete(pdfPath); } catch { }
                pdfPath = null;
            }
        }

        static bool Render(string pdf, string png, int size)
        {
            string exe = ExeOverride, args = ArgsOverride;
            if (exe == null)
            {
                using (RegistryKey k = Registry.CurrentUser.OpenSubKey(ClsidKey))
                {
                    if (k == null) return false;
                    exe = k.GetValue("Exe") as string;
                    args = k.GetValue("Args") as string;
                }
            }
            if (string.IsNullOrEmpty(exe) || !File.Exists(exe)) return false;
            ProcessStartInfo psi = new ProcessStartInfo();
            psi.FileName = exe;
            psi.Arguments = (string.IsNullOrEmpty(args) ? "" : args + " ") +
                "--thumbnail \"" + pdf + "\" \"" + png + "\" " + size;
            psi.UseShellExecute = false;
            psi.CreateNoWindow = true;
            using (Process p = Process.Start(psi))
            {
                if (!p.WaitForExit(30000))
                {
                    try { p.Kill(); } catch { }
                    return false;
                }
                return p.ExitCode == 0 && File.Exists(png);
            }
        }

        static Bitmap Compose(string png, int pages)
        {
            byte[] data = File.ReadAllBytes(png);
            using (MemoryStream ms = new MemoryStream(data))
            using (Image src = Image.FromStream(ms))
            {
                int w = src.Width, h = src.Height;
                Bitmap bmp = new Bitmap(w, h, PixelFormat.Format32bppArgb);
                using (Graphics g = Graphics.FromImage(bmp))
                {
                    g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                    g.DrawImage(src, 0, 0, w, h);
                    using (Pen pen = new Pen(Color.FromArgb(200, 190, 190, 190)))
                        g.DrawRectangle(pen, 0, 0, w - 1, h - 1);
                    if (pages > 0 && Math.Min(w, h) >= 60) DrawBadge(g, w, h, pages);
                }
                return bmp;
            }
        }

        static void DrawBadge(Graphics g, int w, int h, int pages)
        {
            // 緑の文字だけ（背景なし）。白いページでも暗いページでも読めるよう、ごく細い白のふちを付ける
            float fs = Math.Max(14f, Math.Min(w, h) * 0.22f);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            string text = pages.ToString();
            using (FontFamily fam = new FontFamily("Segoe UI"))
            using (GraphicsPath path = new GraphicsPath())
            using (StringFormat sf = new StringFormat(StringFormat.GenericTypographic))
            {
                path.AddString(text, fam, (int)FontStyle.Bold, fs, PointF.Empty, sf);
                RectangleF b = path.GetBounds();
                float margin = Math.Max(3f, fs * 0.25f);
                Matrix m = new Matrix();
                m.Translate(w - margin - b.Right, h - margin - b.Bottom);
                path.Transform(m);
                using (Pen outline = new Pen(Color.FromArgb(235, 255, 255, 255), Math.Max(2f, fs * 0.16f)))
                using (Brush fill = new SolidBrush(Color.FromArgb(0x2A, 0x8A, 0x0F)))
                {
                    outline.LineJoin = LineJoin.Round;
                    g.DrawPath(outline, path);
                    g.FillPath(fill, path);
                }
            }
        }

    }
}
