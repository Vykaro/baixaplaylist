#!/usr/bin/env python3
"""
Baixar playlist do YouTube em MP4, MP3 ou MOV para o DaVinci — script caseiro do Victor.

Usa o yt-dlp por baixo, porque o YouTube muda o tempo todo e é ele
que se mantém funcionando. O resto — pasta, nome dos arquivos,
formato, trecho da playlist — é tudo seu aqui.

Formatos:
    mp4     — vídeo normal (H.264 + AAC).
    mp3     — só o áudio.
    davinci — .MOV com vídeo MPEG-4 e áudio PCM 16 bits, feito para
              importar direto no DaVinci Resolve gratuito no Linux,
              que não aceita H.264/H.265 nem AAC. O áudio PCM não tem
              perda de qualidade; o arquivo final fica maior que o MP4.

Uso:
    python3 baixar_playlist.py "URL_DA_PLAYLIST" --formato mp4
    python3 baixar_playlist.py "URL_DA_PLAYLIST" --formato mp3 --pasta ~/Downloads/musicas
    python3 baixar_playlist.py "URL_DO_VIDEO" --formato davinci
    python3 baixar_playlist.py "URL_DO_VIDEO" --formato mp4

Pré-requisitos (Linux Mint):
    sudo apt install ffmpeg -y
    pip install -U yt-dlp
    # ou: sudo apt install yt-dlp ffmpeg -y

Só usa pra vídeos seus, com licença livre ou com permissão do criador.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

# Conversão para o DaVinci Resolve gratuito no Linux: vídeo MPEG-4
# (q:v 3 = qualidade alta) em .MOV, áudio PCM 16 bits 48 kHz — o par
# que o OBS recomenda para gravar direto para o DaVinci no Linux.
DAVINCI_VIDEO_ARGS = ["-c:v", "mpeg4", "-q:v", "3", "-pix_fmt", "yuv420p"]
DAVINCI_AUDIO_ARGS = ["-c:a", "pcm_s16le", "-ar", "48000"]

downloaded_files = []


def convert_to_davinci_mov(src):
    """Converte um vídeo baixado para .MOV (MPEG-4 + PCM) do DaVinci."""
    src = Path(src)
    dst = src.with_suffix(".mov")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print(f"  ffmpeg não encontrado, não converti: {src.name}")
        return None
    if dst.exists():
        dst.unlink()
    result = subprocess.run(
        [ffmpeg, "-y", "-loglevel", "error", "-i", str(src),
         *DAVINCI_VIDEO_ARGS, *DAVINCI_AUDIO_ARGS, str(dst)],
        capture_output=True, text=True)
    if result.returncode != 0 or not dst.exists():
        print(f"  Falha ao converter {src.name} para .MOV.")
        if result.stderr:
            print("   ", "\n    ".join(result.stderr.strip().splitlines()[-3:]))
        return None
    try:
        src.unlink()  # o .mp4 intermediário não é mais necessário
    except OSError:
        pass
    print(f"  ✔ DaVinci: {dst.name}")
    return dst


def progresso(d):
    status = d.get("status")
    if status == "downloading":
        total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        baixado = d.get("downloaded_bytes", 0)
        if total:
            pct = baixado / total * 100
            print(f"\r  {pct:5.1f}%  {d.get('filename', '')}", end="", flush=True)
    elif status == "finished":
        print(f"\n  ✔ {d.get('filename', '')}")
        filename = d.get("filename", "")
        if filename and filename not in downloaded_files:
            downloaded_files.append(filename)


def main():
    parser = argparse.ArgumentParser(
        description="Baixa vídeo ou playlist inteira do YouTube em MP4, MP3 ou MOV para o DaVinci."
    )
    parser.add_argument("url", help="URL do vídeo ou da playlist")
    parser.add_argument(
        "--formato",
        choices=["mp4", "mp3", "davinci"],
        default="mp4",
        help="mp4 = vídeo, mp3 = só o áudio, davinci = .MOV p/ DaVinci Resolve no Linux (padrão: mp4)",
    )
    parser.add_argument(
        "--pasta",
        default=str(Path.home() / "Downloads" / "YouTube"),
        help="Pasta onde salvar (padrão: ~/Downloads/YouTube)",
    )
    parser.add_argument("--inicio", type=int, default=None,
                        help="Começar a partir do item Nº da playlist")
    parser.add_argument("--fim", type=int, default=None,
                        help="Parar no item Nº da playlist")
    args = parser.parse_args()

    try:
        import yt_dlp
    except ImportError:
        print("Falta o yt-dlp. Instala com:  pip install -U yt-dlp")
        return 1

    pasta = Path(args.pasta).expanduser()
    pasta.mkdir(parents=True, exist_ok=True)

    # Nome: 001 - Título.ext  — dentro de uma pasta com o nome da playlist
    modelo_saida = str(pasta / "%(playlist_title)s" / "%(playlist_index)03d - %(title)s.%(ext)s")

    opcoes = {
        "outtmpl": modelo_saida,
        "yes_playlist": True,
        "noplaylist": False,
        "progress_hooks": [progresso],
        "ignoreerrors": True,
        "quiet": False,
        "no_warnings": False,
    }

    if args.inicio is not None:
        opcoes["playlist_start"] = args.inicio
    if args.fim is not None:
        opcoes["playlist_end"] = args.fim

    if args.formato == "mp3":
        opcoes.update({
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "0",  # 0 = melhor qualidade
            }],
        })
    else:
        # MP4 e DaVinci baixam o mesmo vídeo; o DaVinci é convertido
        # para .MOV logo depois, no fim do download.
        opcoes.update({
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "merge_output_format": "mp4",
        })

    print(f"Baixando em {args.formato.upper()} para: {pasta}")
    print(f"URL: {args.url}\n")

    try:
        with yt_dlp.YoutubeDL(opcoes) as ydl:
            ydl.download([args.url])
    except Exception as e:
        print(f"\nErro: {e}", file=sys.stderr)
        print("Dica: atualiza o yt-dlp com  pip install -U yt-dlp", file=sys.stderr)
        return 1

    if args.formato == "davinci":
        print("\nConvertendo para o formato do DaVinci "
              "(.MOV, MPEG-4 + PCM)…")
        converted = 0
        for src in list(downloaded_files):
            if Path(src).is_file() and convert_to_davinci_mov(src):
                converted += 1
        if converted:
            print(f"\n{converted} arquivo(s) em .MOV, prontos "
                  "para o DaVinci Resolve.")
        else:
            print("\nNão consegui converter nenhum arquivo — "
                  "os MP4 baixados foram mantidos.")

    print("\nPronto!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
