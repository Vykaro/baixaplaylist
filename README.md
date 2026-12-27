# BaixaPlaylist

GUI em Python + Tkinter para baixar playlist do YouTube em MP4, MP3 ou
.MOV compatível com o DaVinci Resolve gratuito no Linux (que não aceita
H.264/H.265 nem AAC), sem precisar de terminal.

- `baixar_playlist_gui.py` — a interface gráfica
- `baixar_playlist.py` — a lógica de download/conversão
- `BaixaPlaylist.spec` — receita do PyInstaller para o AppImage

Os binários (AppImage, ffmpeg estático, ambiente de build) não ficam
neste repositório — só o código-fonte, o ícone e a receita de build.
