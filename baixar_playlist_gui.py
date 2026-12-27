#!/usr/bin/env python3
"""
BaixaPlaylist — GUI para baixar vídeos ou playlists do YouTube em MP4, MP3
ou MOV para o DaVinci Resolve no Linux.

Usa o yt-dlp por baixo (é ele que se mantém funcionando quando o
YouTube muda). Interface caseira em Tkinter, sem dependências pesadas.

Formatos:
    MP4     — vídeo normal (H.264 + AAC).
    MP3     — só o áudio.
    DaVinci — .MOV com vídeo MPEG-4 e áudio PCM 16 bits, feito para
              importar direto no DaVinci Resolve gratuito no Linux,
              que não aceita H.264/H.265 nem AAC. Usa o preset do
              Diolinux ("MPEG 4 - Mantem formato"). O áudio PCM não
              tem perda de qualidade; o arquivo final fica maior que o MP4.
    DaVinci leve — igual ao DaVinci, mas com q:v 6 em vez de máxima
              (q:v 0): arquivo bem menor, qualidade parecida com o
              MP4 1080p do YouTube, ainda compatível com o DaVinci.

Criado pela Teto 💖 — assistente do Victor.

Uso:
    python3 baixar_playlist_gui.py
    # ou, depois de empacotado:
    ./BaixaPlaylist-x86_64.AppImage

Pré-requisitos:
    - ffmpeg instalado no sistema (sudo apt install ffmpeg -y),
      OU a versão empacotada no AppImage (usr/bin/ffmpeg).
    - yt-dlp (já vem embutido no AppImage).

Use só para vídeos seus, com licença livre (Creative Commons etc.)
ou com permissão do criador.
"""

import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

APP_NAME = "BaixaPlaylist"
VERSION = "1.3.1"
DEFAULT_FOLDER = str(Path.home() / "Downloads" / "YouTube")
LOGO_FILE = "baixar_playlist_logo.png"

# Cores da Teto para enfeitar a interface: vermelho, branco e preto.
TETO_RED = "#C1121F"
TETO_DARK_RED = "#7F0E18"
TETO_BLACK = "#1A1A1A"
TETO_WHITE = "#FFFFFF"
TETO_SOFT = "#FFF5F5"  # branco rosado, para o fundo do registro

# Conversão para o DaVinci Resolve gratuito no Linux — preset do
# Diolinux (winff_resolve_diolinux.xml, "MPEG 4 - Mantem formato"):
# vídeo MPEG-4 em qualidade máxima (q:v 0) em .MOV, áudio PCM 16 bits.
# A opção leve usa q:v 6: mesmo formato compatível, arquivo bem menor.
# O Resolve gratuito no Linux não decodifica H.264/H.265 e não
# decodifica AAC (nem o Studio, no Linux), por isso o áudio é PCM.
DAVINCI_FFMPEG_ARGS = ["-map", "0", "-c:v", "mpeg4", "-q:v", "0",
                       "-c:a", "pcm_s16le"]
DAVINCI_LIGHT_FFMPEG_ARGS = ["-map", "0", "-c:v", "mpeg4", "-q:v", "6",
                             "-c:a", "pcm_s16le"]
DAVINCI_VIDEO_EXTS = {".mp4", ".webm", ".mkv", ".mov"}


def resource_path(name):
    """Acha um arquivo embutido (logo): PyInstaller, AppDir ou script."""
    candidates = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(Path(meipass) / name)
    appdir = os.environ.get("APPDIR")
    if appdir:
        candidates.append(Path(appdir) / name)
        candidates.append(Path(appdir) / "usr" / "bin" / name)
    candidates.append(Path(sys.executable).resolve().parent / name)
    candidates.append(Path(__file__).resolve().parent / name)
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def find_ffmpeg():
    """Procura o ffmpeg embutido no AppImage, senão usa o do sistema."""
    candidates = []

    # Dentro do AppImage / PyInstaller: ao lado do executável e em usr/bin
    exe_dir = Path(sys.executable).resolve().parent
    candidates.append(exe_dir / "ffmpeg")
    candidates.append(exe_dir / "usr" / "bin" / "ffmpeg")
    # AppImage desmontado: AppDir/usr/bin/ffmpeg (via APPDIR)
    appdir = os.environ.get("APPDIR")
    if appdir:
        candidates.append(Path(appdir) / "usr" / "bin" / "ffmpeg")
    # Ao lado deste script (dev)
    candidates.append(Path(__file__).resolve().parent / "ffmpeg")

    for cand in candidates:
        if cand.is_file() and os.access(cand, os.X_OK):
            return str(cand.parent)
    return None


def find_ffmpeg_exe():
    """Caminho do executável ffmpeg (embutido ou do sistema)."""
    ffmpeg_dir = find_ffmpeg()
    if ffmpeg_dir:
        return str(Path(ffmpeg_dir) / "ffmpeg")
    import shutil
    return shutil.which("ffmpeg")


def convert_to_davinci_mov(src, log, qv="0"):
    """Converte um vídeo baixado para .MOV (MPEG-4 + PCM) do DaVinci.

    Usa o preset do Diolinux ("MPEG 4 - Mantem formato"). qv="0" é a
    qualidade máxima; qv="6" é a opção leve, mesmo formato compatível
    e arquivo bem menor. Devolve o caminho do .MOV em caso de sucesso,
    ou None se falhar (nesse caso o arquivo original é mantido).
    """
    src = Path(src)
    dst = src.with_suffix(".mov")
    ffmpeg = find_ffmpeg_exe()
    if not ffmpeg:
        log("  ffmpeg não encontrado, não consegui converter para "
            f".MOV: {src.name}\n")
        return None
    if dst.exists():
        dst.unlink()
    args = (DAVINCI_FFMPEG_ARGS if qv == "0"
            else ["-map", "0", "-c:v", "mpeg4", "-q:v", qv,
                  "-c:a", "pcm_s16le"])
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-i", str(src),
           *args, str(dst)]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0 or not dst.exists():
        # Sem trilha de áudio aproveitável: tenta só o vídeo.
        err = (result.stderr or "").strip().splitlines()
        log(f"  A conversão com áudio falhou em {src.name}:\n")
        for line in err[-3:]:
            log(f"    {line}\n")
        log("  Tentando só o vídeo…\n")
        cmd_video_only = [ffmpeg, "-y", "-loglevel", "error", "-i", str(src),
                          "-map", "0:v", "-c:v", "mpeg4", "-q:v", qv,
                          "-an", str(dst)]
        result = subprocess.run(cmd_video_only, capture_output=True, text=True)
        if result.returncode != 0 or not dst.exists():
            log(f"  Falha ao converter {src.name} para .MOV:\n")
            for line in err[-3:]:
                log(f"    {line}\n")
            return None
        log("  (aviso: o .MOV saiu sem áudio)\n")
    try:
        src.unlink()  # o arquivo intermediário não é mais necessário
    except OSError:
        pass
    log(f"  ✔ DaVinci: {dst.name}\n")
    return dst


def collect_davinci_sources(downloaded_files, folder, download_start):
    """Arquivos de vídeo baixados que precisam virar .MOV.

    O hook de progresso do yt-dlp só entrega os arquivos temporários
    de vídeo/áudio (ex.: .f396.mp4), que são apagados depois da
    junção — por isso a v1.1.0 não convertia nada e deixava o MP4.
    A fonte confiável é o hook de pós-processamento (o arquivo final
    já juntado) e, como reserva, uma varredura na pasta de destino
    por vídeos criados durante o download.
    """
    found = []
    for candidate in downloaded_files:
        path = Path(candidate)
        if (path.is_file() and path.suffix.lower() in DAVINCI_VIDEO_EXTS
                and path not in found):
            found.append(path)
    if not found:
        folder = Path(folder)
        for path in sorted(folder.rglob("*")):
            if (path.is_file()
                    and path.suffix.lower() in DAVINCI_VIDEO_EXTS
                    and path.stat().st_mtime >= download_start - 5):
                found.append(path)
    return found


class App(tk.Tk):
    def __init__(self):
        # className define o WM_CLASS da janela: precisa ser igual ao
        # StartupWMClass do .desktop, senão a barra de tarefas (e o
        # Gear Lever) não associa a janela aberta ao ícone do app e
        # mostra um ícone genérico/duplicado.
        super().__init__(className="BaixaPlaylist")
        self.title(f"{APP_NAME} — baixar playlist do YouTube")
        self.geometry("640x580")
        self.minsize(560, 500)
        self.configure(background=TETO_WHITE)
        self._apply_theme()
        self.msg_queue = queue.Queue()
        self.downloading = False
        self._build_ui()
        self.after(150, self._drain_queue)

    def _apply_theme(self):
        """Tema nas cores da Teto: vermelho, branco e preto."""
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TFrame", background=TETO_WHITE)
        style.configure("RedBar.TFrame", background=TETO_RED)
        style.configure("TLabel", background=TETO_WHITE,
                        foreground=TETO_BLACK)
        style.configure("Title.TLabel", foreground=TETO_RED)
        style.configure("Subtitle.TLabel", foreground="#666666")
        style.configure("Credits.TLabel", foreground=TETO_RED)
        style.configure("TRadiobutton", background=TETO_WHITE,
                        foreground=TETO_BLACK)
        style.configure("TEntry", fieldbackground=TETO_WHITE,
                        foreground=TETO_BLACK)
        style.configure("TSpinbox", fieldbackground=TETO_WHITE,
                        foreground=TETO_BLACK)
        style.configure("TButton", background="#F2F2F2",
                        foreground=TETO_BLACK)
        style.configure("Accent.TButton", background=TETO_RED,
                        foreground=TETO_WHITE, borderwidth=0,
                        focusthickness=0, font=("", 10, "bold"))
        style.map("Accent.TButton",
                  background=[("active", TETO_DARK_RED),
                              ("pressed", TETO_DARK_RED),
                              ("disabled", "#E8A0A6")],
                  foreground=[("disabled", TETO_WHITE)])

    # ---- UI ----
    def _build_ui(self):
        pad = {"padx": 10, "pady": 5}

        frm = ttk.Frame(self)
        frm.pack(fill="both", expand=True)

        # Cabeçalho com a logo e os créditos da Teto.
        header = ttk.Frame(frm)
        header.pack(fill="x", **pad)
        self._logo_img = None
        logo_path = resource_path(LOGO_FILE)
        if logo_path:
            try:
                img = tk.PhotoImage(file=str(logo_path))
                self._logo_img = img.subsample(8, 8)  # 512px -> 64px
                ttk.Label(header, image=self._logo_img).pack(side="left")
                try:
                    self.iconphoto(True, self._logo_img)
                except tk.TclError:
                    pass
            except tk.TclError:
                self._logo_img = None
        title_col = ttk.Frame(header)
        title_col.pack(side="left", padx=(10, 0))
        ttk.Label(title_col, text=APP_NAME, style="Title.TLabel",
                  font=("", 16, "bold")).pack(anchor="w")
        ttk.Label(title_col, text=f"v{VERSION} — criado pela Teto 💖",
                  style="Subtitle.TLabel").pack(anchor="w")

        # Faixinha vermelha separando o cabeçalho do resto.
        ttk.Frame(frm, height=3, style="RedBar.TFrame").pack(fill="x",
                                                             padx=10, pady=(2, 4))

        ttk.Label(frm, text="URL do vídeo ou da playlist:").pack(anchor="w", **pad)
        self.url_var = tk.StringVar()
        ttk.Entry(frm, textvariable=self.url_var).pack(fill="x", **pad)

        ttk.Label(frm, text="Formato:").pack(anchor="w", **pad)
        self.format_var = tk.StringVar(value="mp4")
        fmt = ttk.Frame(frm)
        fmt.pack(anchor="w", **pad)
        ttk.Radiobutton(fmt, text="MP4 — vídeo", variable=self.format_var,
                        value="mp4").pack(side="left", padx=(0, 12))
        ttk.Radiobutton(fmt, text="MP3 — só o áudio", variable=self.format_var,
                        value="mp3").pack(side="left", padx=(0, 12))
        ttk.Radiobutton(fmt, text="DaVinci — .MOV p/ editar",
                        variable=self.format_var,
                        value="davinci").pack(side="left", padx=(0, 12))
        ttk.Radiobutton(fmt, text="DaVinci leve — .MOV menor",
                        variable=self.format_var,
                        value="davinci-leve").pack(side="left")
        ttk.Label(frm, text="DaVinci: .MOV com vídeo MPEG-4 e áudio PCM, "
                  "pronto pra importar no DaVinci Resolve gratuito no Linux. "
                  "A opção leve usa qualidade q:v 6 e o arquivo fica bem menor.",
                  wraplength=600, foreground="gray").pack(anchor="w", **pad)

        ttk.Label(frm, text="Pasta de destino:").pack(anchor="w", **pad)
        folder_row = ttk.Frame(frm)
        folder_row.pack(fill="x", **pad)
        self.folder_var = tk.StringVar(value=DEFAULT_FOLDER)
        ttk.Entry(folder_row, textvariable=self.folder_var).pack(
            side="left", fill="x", expand=True)
        ttk.Button(folder_row, text="Escolher…",
                   command=self._choose_folder).pack(side="left", padx=(8, 0))

        range_row = ttk.Frame(frm)
        range_row.pack(fill="x", **pad)
        ttk.Label(range_row, text="Itens da playlist (opcional):").pack(
            side="left")
        ttk.Label(range_row, text="de").pack(side="left", padx=(12, 4))
        self.start_var = tk.StringVar()
        ttk.Spinbox(range_row, from_=1, to=10000, width=6,
                    textvariable=self.start_var).pack(side="left")
        ttk.Label(range_row, text="até").pack(side="left", padx=(8, 4))
        self.end_var = tk.StringVar()
        ttk.Spinbox(range_row, from_=1, to=10000, width=6,
                    textvariable=self.end_var).pack(side="left")

        btn_row = ttk.Frame(frm)
        btn_row.pack(fill="x", **pad)
        self.btn_download = ttk.Button(btn_row, text="⬇ Baixar",
                                       style="Accent.TButton",
                                       command=self._start_download)
        self.btn_download.pack(side="left")
        self.status_var = tk.StringVar(value="Pronto.")
        ttk.Label(btn_row, textvariable=self.status_var).pack(
            side="left", padx=(12, 0))

        ttk.Label(frm, text="Progresso / registro:").pack(anchor="w", **pad)
        self.log = scrolledtext.ScrolledText(frm, height=14, wrap="word",
                                             state="disabled",
                                             background=TETO_SOFT,
                                             foreground=TETO_BLACK,
                                             borderwidth=1,
                                             relief="solid")
        self.log.pack(fill="both", expand=True, **pad)

        note = ("Use só para vídeos seus, com licença livre "
                "(Creative Commons etc.) ou com permissão do criador.")
        ttk.Label(frm, text=note, wraplength=600,
                  foreground="gray").pack(anchor="w", **pad)
        ttk.Label(frm, text="Feito com 💖 pela Teto — assistente do Victor",
                  style="Credits.TLabel").pack(anchor="w", **pad)

    def _choose_folder(self):
        folder = filedialog.askdirectory(initialdir=self.folder_var.get())
        if folder:
            self.folder_var.set(folder)

    # ---- log via fila (thread-safe) ----
    def _log(self, text):
        self.msg_queue.put(("log", text))

    def _set_status(self, text):
        self.msg_queue.put(("status", text))

    def _drain_queue(self):
        try:
            while True:
                kind, text = self.msg_queue.get_nowait()
                if kind == "log":
                    self.log.configure(state="normal")
                    self.log.insert("end", text)
                    self.log.see("end")
                    self.log.configure(state="disabled")
                elif kind == "status":
                    self.status_var.set(text)
                elif kind == "done":
                    self.downloading = False
                    self.btn_download.configure(state="normal")
        except queue.Empty:
            pass
        self.after(150, self._drain_queue)

    # ---- download ----
    def _start_download(self):
        if self.downloading:
            return
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("Falta a URL",
                                   "Cole a URL do vídeo ou da playlist.")
            return
        self.downloading = True
        self.btn_download.configure(state="disabled")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self._set_status("Baixando…")
        thread = threading.Thread(target=self._download_worker,
                                  args=(url,), daemon=True)
        thread.start()

    def _download_worker(self, url):
        fmt = self.format_var.get()
        folder = Path(self.folder_var.get()).expanduser()
        self.downloaded_files = []
        download_start = time.time()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            self._log(f"Não consegui criar a pasta: {exc}\n")
            self._set_status("Erro ao criar a pasta.")
            self.msg_queue.put(("done", ""))
            return

        try:
            import yt_dlp
        except ImportError:
            self._log("yt-dlp não encontrado. No AppImage ele já vem "
                      "embutido; se você rodou o .py direto, instale com:\n"
                      "  pip install -U yt-dlp\n")
            self._set_status("Erro: yt-dlp não encontrado.")
            self.msg_queue.put(("done", ""))
            return

        outtmpl = str(folder / "%(playlist_title)s" /
                      "%(playlist_index)03d - %(title)s.%(ext)s")

        opts = {
            "outtmpl": outtmpl,
            "yes_playlist": True,
            "noplaylist": False,
            "ignoreerrors": True,
            "quiet": True,
            "no_warnings": True,
            "progress_hooks": [self._progress_hook],
            "postprocessor_hooks": [self._postprocessor_hook],
        }
        ffmpeg_dir = find_ffmpeg()
        if ffmpeg_dir:
            opts["ffmpeg_location"] = ffmpeg_dir

        start = self.start_var.get().strip()
        end = self.end_var.get().strip()
        try:
            if start:
                opts["playlist_start"] = int(start)
            if end:
                opts["playlist_end"] = int(end)
        except ValueError:
            self._log("Os campos 'de' / 'até' precisam ser números.\n")
            self._set_status("Erro: intervalo inválido.")
            self.msg_queue.put(("done", ""))
            return

        if fmt == "mp3":
            opts.update({
                "format": "bestaudio/best",
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "0",
                }],
            })
        else:
            # MP4 e DaVinci baixam o mesmo vídeo; o DaVinci é convertido
            # para .MOV logo depois, no fim do download.
            opts.update({
                "format": ("bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                           "best[ext=mp4]/best"),
                "merge_output_format": "mp4",
            })

        self._log(f"Baixando em {fmt.upper()} para: {folder}\nURL: {url}\n\n")
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
        except Exception as exc:  # noqa: BLE001
            self._log(f"\nErro: {exc}\n")
            self._log("Dica: o yt-dlp desatualiza com frequência. "
                      "Baixe uma versão nova do AppImage ou rode "
                      "pip install -U yt-dlp, se estiver usando o .py.\n")
            self._set_status("Erro durante o download.")
            self.msg_queue.put(("done", ""))
            return

        self._log("\nPronto! Arquivos salvos em: "
                  f"{folder}\n")
        if fmt in ("davinci", "davinci-leve"):
            qv = "0" if fmt == "davinci" else "6"
            leve = " (leve, q:v 6)" if qv == "6" else ""
            self._log("\nConvertendo para o formato do DaVinci "
                      f"(.MOV, MPEG-4 + PCM, preset do Diolinux){leve}…\n")
            sources = collect_davinci_sources(
                self.downloaded_files, folder, download_start)
            if not sources:
                self._log("  ERRO: não achei nenhum vídeo baixado para "
                          "converter. Os arquivos ficaram como estavam.\n")
            converted = 0
            for src in sources:
                self._log(f"  Convertendo: {src.name}\n")
                if convert_to_davinci_mov(src, self._log, qv=qv):
                    converted += 1
            if converted:
                self._log(f"\n{converted} arquivo(s) em .MOV, prontos "
                          "para o DaVinci Resolve.\n")
            elif sources:
                self._log("\nNão consegui converter nenhum arquivo — "
                          "os arquivos baixados foram mantidos.\n")
        self._set_status("Concluído.")
        self.msg_queue.put(("done", ""))

    def _progress_hook(self, d):
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes", 0)
            name = d.get("filename", "")
            if total:
                pct = downloaded / total * 100
                self._log(f"\r  {pct:5.1f}%  {name}\n")
            else:
                self._log(f"  baixando {name}\n")
        elif status == "finished":
            self._log(f"  ✔ {d.get('filename', '')}\n")

    def _postprocessor_hook(self, d):
        # Chamado depois de cada pós-processamento, com o arquivo
        # final já juntado — ao contrário do hook de progresso, que
        # só vê os temporários de vídeo/áudio (apagados na junção).
        if d.get("status") != "finished":
            return
        info = d.get("info_dict") or {}
        filepath = info.get("filepath")
        if filepath and filepath not in self.downloaded_files:
            self.downloaded_files.append(filepath)


def print_help():
    print(f"{APP_NAME} {VERSION} — baixa vídeos/playlists do YouTube")
    print()
    print("Uso gráfico:")
    print(f"  ./{APP_NAME}-x86_64.AppImage")
    print("  python3 baixar_playlist_gui.py")
    print()
    print("Opções:")
    print("  --help, -h     mostra esta ajuda")
    print("  --version      mostra a versão")
    print()
    print("Na janela: cole a URL, escolha MP4, MP3, DaVinci ou DaVinci leve,")
    print("escolha a pasta e clique em Baixar.")


def main():
    if "--help" in sys.argv or "-h" in sys.argv:
        print_help()
        return 0
    if "--version" in sys.argv:
        print(f"{APP_NAME} {VERSION}")
        return 0
    app = App()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
