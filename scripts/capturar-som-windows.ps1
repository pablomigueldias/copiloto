# Escreve no stdout o som que o Windows está tocando: PCM s16le, 16 kHz, mono.
# Chamado por app/dominios/transcricao/captura.py; avisa "PRONTO" no stderr ao começar.
#
# WASAPI em modo loopback, compilado na hora pelo .NET que já vem no Windows:
# nada para instalar. Termina quando o outro lado do pipe fecha.
# C# 5 e só ASCII no codigo: e o que o PowerShell 5.1 compila e le sem BOM.
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;

[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class Enumerador {}

[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IEnumerador {
  void EnumAudioEndpoints(int fluxo, int estado, out IntPtr lista);
  void GetDefaultAudioEndpoint(int fluxo, int papel, out IDispositivo d);
}
[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IDispositivo {
  void Activate(ref Guid iid, int ctx, IntPtr p, [MarshalAs(UnmanagedType.IUnknown)] out object o);
  void OpenPropertyStore(int acesso, out IntPtr p);
  void GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
}
[ComImport, Guid("1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ICliente {
  void Initialize(int modo, uint flags, long duracao, long periodo, ref Formato f, IntPtr sessao);
  void GetBufferSize(out uint n);
  void GetStreamLatency(out long l);
  void GetCurrentPadding(out uint n);
  void IsFormatSupported(int modo, IntPtr f, out IntPtr perto);
  void GetMixFormat(out IntPtr f);
  void GetDevicePeriod(out long a, out long b);
  void Start();
  void Stop();
  void Reset();
  void SetEventHandle(IntPtr h);
  void GetService(ref Guid iid, [MarshalAs(UnmanagedType.IUnknown)] out object o);
}
[ComImport, Guid("C8ADBD64-E71E-48A0-A4DE-185C395CD317"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ICaptura {
  void GetBuffer(out IntPtr dados, out uint quadros, out uint flags, out ulong a, out ulong b);
  void ReleaseBuffer(uint quadros);
  void GetNextPacketSize(out uint quadros);
}
[StructLayout(LayoutKind.Sequential, Pack = 2)]
struct Formato {
  public ushort tag, canais; public uint taxa, bytesSeg; public ushort bloco, bits, extra;
}

public static class Loopback {
  const int TAXA = 16000;
  // LOOPBACK | AUTOCONVERTPCM | SRC_DEFAULT_QUALITY: o Windows converte sozinho.
  const uint FLAGS = 0x00020000u | 0x80000000u | 0x08000000u;

  static IDispositivo Padrao(IEnumerador e, out string id) {
    IDispositivo d; e.GetDefaultAudioEndpoint(0, 0, out d); d.GetId(out id); return d;
  }

  public static void Rodar() {
    Stream saida = Console.OpenStandardOutput();
    IEnumerador e = (IEnumerador)(object)new Enumerador();
    Stopwatch relogio = null;
    long escritos = 0;
    while (true) {
      try {
        string id;
        IDispositivo d = Padrao(e, out id);
        object o; Guid g = typeof(ICliente).GUID;
        d.Activate(ref g, 23, IntPtr.Zero, out o);
        ICliente c = (ICliente)o;
        Formato f = new Formato();
        f.tag = 1; f.canais = 1; f.taxa = TAXA; f.bits = 16; f.bloco = 2; f.bytesSeg = TAXA * 2;
        c.Initialize(0, FLAGS, 10000000, 0, ref f, IntPtr.Zero);
        g = typeof(ICaptura).GUID;
        c.GetService(ref g, out o);
        ICaptura cap = (ICaptura)o;
        c.Start();
        if (relogio == null) {
          relogio = Stopwatch.StartNew();
          Console.Error.WriteLine("PRONTO"); Console.Error.Flush();
        }
        try {
          int voltas = 0;
          while (true) {
            uint n; cap.GetNextPacketSize(out n);
            while (n > 0) {
              IntPtr p; uint q, fl; ulong a, b;
              cap.GetBuffer(out p, out q, out fl, out a, out b);
              byte[] buf = new byte[q * 2];
              if ((fl & 2) == 0) Marshal.Copy(p, buf, 0, buf.Length);
              cap.ReleaseBuffer(q);
              Escrever(saida, buf); escritos += q;
              cap.GetNextPacketSize(out n);
            }
            escritos += Silencio(saida, relogio, escritos);
            // Troquei de fone no meio da aula: segue a nova saida padrao.
            if (++voltas % 50 == 0) {
              string atual; Padrao(e, out atual);
              if (atual != id) break;
            }
            Thread.Sleep(20);
          }
        } finally { try { c.Stop(); } catch (COMException) {} }
      } catch (COMException erro) {
        // Antes do primeiro som, erro e erro. Depois, o aparelho sumiu: tenta de novo.
        if (relogio == null) throw;
        Console.Error.WriteLine(erro.Message);
        escritos += Silencio(saida, relogio, escritos);
        Thread.Sleep(500);
      }
    }
  }

  // Com nada tocando o WASAPI nao entrega pacote nenhum. Sem preencher, o tempo
  // da gravacao pararia e o pedaco de 20 s nunca fecharia.
  static long Silencio(Stream s, Stopwatch r, long escritos) {
    long falta = r.ElapsedMilliseconds * TAXA / 1000 - escritos;
    if (falta < TAXA / 2) return 0;
    falta -= TAXA / 5;
    Escrever(s, new byte[falta * 2]);
    return falta;
  }

  static void Escrever(Stream s, byte[] b) {
    try { s.Write(b, 0, b.Length); s.Flush(); }
    catch (IOException) { Environment.Exit(0); }
  }
}
'@
[Loopback]::Rodar()
