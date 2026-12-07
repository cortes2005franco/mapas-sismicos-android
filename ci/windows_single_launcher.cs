using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Diagnostics;
using System.Threading;
using System.Windows.Forms;
using System.Drawing;

internal static class Launcher
{
    private const string Version = "0.4.19";
    private const string PayloadHash = "1b0a9873f86ecef2997f1439aa6cb3fc038990de0879afcc8b66b1237f5ad6da";
    private const string PayloadResource = "MapasSismicos.payload.zip";
    private static string CacheRoot()
    {
        string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (String.IsNullOrEmpty(local)) throw new IOException("No se encontró la carpeta local de Windows.");
        return Path.Combine(local, "MapasSismicos", "programa", Version + "-" + PayloadHash.Substring(0,16));
    }
    private static bool Ready(string root)
    {
        string marker=Path.Combine(root,".atlas-completo");
        return File.Exists(marker) && File.ReadAllText(marker)==PayloadHash
            && File.Exists(Path.Combine(root,"Mapas-Sismicos.exe"))
            && File.Exists(Path.Combine(root,"_internal","python312.dll"))
            && File.Exists(Path.Combine(root,"data","editorial_v1","manifest.json"))
            && File.Exists(Path.Combine(root,"data","cities","geonames_fast.sqlite3"))
            && File.Exists(Path.Combine(root,"data","admin1","epicenter_territory_v1.sqlite3"));
    }
    private static void Prepare(string root, bool silent)
    {
        if (Ready(root)) return;
        Directory.CreateDirectory(Path.GetDirectoryName(root));
        string temp=root+".tmp-"+Guid.NewGuid().ToString("N");
        Directory.CreateDirectory(temp);
        Form splash=null;
        ProgressBar bar=null;
        Label label=null;
        try
        {
            if (!silent)
            {
                splash=new Form();
                splash.Text="Mapas Sísmicos "+Version;
                splash.ClientSize=new Size(440,112);
                splash.FormBorderStyle=FormBorderStyle.FixedDialog;
                splash.StartPosition=FormStartPosition.CenterScreen;
                splash.ControlBox=false;
                label=new Label();
                label.Text="Preparando el atlas offline por primera vez...";
                label.SetBounds(16,15,410,45);
                bar=new ProgressBar();
                bar.SetBounds(16,69,408,23);
                bar.Maximum=100;
                splash.Controls.Add(label);
                splash.Controls.Add(bar);
                splash.Show();
                splash.Refresh();
            }
            using (Stream resource=Assembly.GetExecutingAssembly().GetManifestResourceStream(PayloadResource))
            {
                if (resource==null) throw new IOException("El paquete interno no está disponible.");
                using (ZipArchive zip=new ZipArchive(resource,ZipArchiveMode.Read,false))
                {
                    string prefix=Path.GetFullPath(temp)+Path.DirectorySeparatorChar;
                    long total=0,done=0;
                    foreach (ZipArchiveEntry item in zip.Entries) total+=item.Length;
                    if (total<=0 || total>8L*1024*1024*1024) throw new IOException("Atlas interno inválido.");
                    foreach (ZipArchiveEntry item in zip.Entries)
                    {
                        string name=item.FullName.Replace('\\','/');
                        if (!name.StartsWith("Mapas-Sismicos/",StringComparison.Ordinal))
                            throw new IOException("Ruta interna inesperada: "+name);
                        name=name.Substring("Mapas-Sismicos/".Length);
                        if (name.Length==0) continue;
                        if (name.Contains(":")) throw new IOException("Ruta interna inválida.");
                        string target=Path.GetFullPath(Path.Combine(temp,name));
                        if (!target.StartsWith(prefix,StringComparison.OrdinalIgnoreCase))
                            throw new IOException("Ruta fuera de la carpeta de la aplicación.");
                        if (name.EndsWith("/")) Directory.CreateDirectory(target);
                        else
                        {
                            Directory.CreateDirectory(Path.GetDirectoryName(target));
                            using(Stream input=item.Open())
                            using(FileStream output=new FileStream(target,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                                input.CopyTo(output,1024*1024);
                        }
                        done+=item.Length;
                        if (bar!=null)
                        {
                            int pct=(int)Math.Min(100,done*100/total);
                            if (bar.Value!=pct)
                            {
                                bar.Value=pct;
                                label.Text="Preparando el atlas offline: "+pct+"% (solo la primera vez)";
                                splash.Refresh();
                                Application.DoEvents();
                            }
                        }
                    }
                }
            }
            File.WriteAllText(Path.Combine(temp,".atlas-completo"),PayloadHash);
            if (!Ready(temp)) throw new IOException("El paquete interno está incompleto.");
            if (Directory.Exists(root)) Directory.Delete(root,true);
            Directory.Move(temp,root);
        }
        finally
        {
            if (splash!=null) splash.Dispose();
            if (Directory.Exists(temp)) Directory.Delete(temp,true);
        }
    }
    [STAThread]
    private static int Main(string[] args)
    {
        bool test=args.Length==2 && args[0]=="--self-test";
        try
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string root=CacheRoot();
            using (Mutex mutex=new Mutex(false,@"Local\MapasSismicos-0419-"+PayloadHash.Substring(0,16)))
            {
                bool locked=false;
                try
                {
                    try { locked=mutex.WaitOne(TimeSpan.FromMinutes(5)); }
                    catch (AbandonedMutexException) { locked=true; }
                    if (!locked) throw new IOException("Otra apertura está preparando los archivos. Vuelve a intentar.");
                    Prepare(root,test);
                }
                finally { if (locked) mutex.ReleaseMutex(); }
            }
            ProcessStartInfo info=new ProcessStartInfo();
            info.FileName=Path.Combine(root,"Mapas-Sismicos.exe");
            info.WorkingDirectory=root;
            info.UseShellExecute=false;
            if (test)
            {
                string report=Path.GetFullPath(args[1]);
                if (report.Contains("\"")) throw new ArgumentException("Ruta de informe inválida.");
                info.Arguments="--self-test \""+report+"\"";
            }
            using (Process child=Process.Start(info))
            {
                if (child==null) throw new IOException("No se pudo abrir Mapas Sísmicos.");
                if (test) { child.WaitForExit(); return child.ExitCode; }
            }
            return 0;
        }
        catch(Exception e)
        {
            if (test) File.WriteAllText(Path.GetFullPath(args[1]),e.ToString());
            else MessageBox.Show("No se pudo abrir Mapas Sísmicos:\n"+e.Message,
                                 "Mapas Sísmicos",MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        }
    }
}
