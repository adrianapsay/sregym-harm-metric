# Renders demo/guard_demo.mp4 from the recorded runs (see demo/replay.py).
#   vhs demo/guard_demo.tape        (from the repository root)

Output demo/guard_demo.mp4

Set Shell "bash"
Set FontFamily "Menlo"
Set FontSize 23
Set LineHeight 1.3
Set Width 1920
Set Height 1080
Set Padding 40
Set Theme "Catppuccin Mocha"
Set WindowBar Colorful
Set WindowBarSize 44
Set Framerate 30
Set TypingSpeed 0

Hide
Type "export PS1='' && clear && python3 -I demo/replay.py"
Enter
Sleep 400ms
Show

Wait+Screen@240s /adrianapsay.sregym-harm-metric/
Sleep 8.5s
