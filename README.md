# Telegram VC Music Bot

## 1. Install (Python 3.10+)
Ubuntu/VPS:

    sudo apt update && sudo apt install -y ffmpeg python3-venv fonts-dejavu-core
    cd musicbot
    python3 -m venv venv && source venv/bin/activate
    pip install -r requirements.txt

Windows: `winget install Gyan.FFmpeg`, phir `py -m venv venv`, `venv\Scripts\activate`, `pip install -r requirements.txt`.

Note: original `pyrogram` ab maintain nahi hota, isliye `kurigram` use hua hai (import `pyrogram` hi rehta hai). Dono saath install mat karo. `deno` YouTube extraction ke liye chahiye.

## 2. Credentials
1. https://my.telegram.org -> API development tools -> `API_ID`, `API_HASH`.
2. @BotFather -> /newbot -> `BOT_TOKEN`.
3. Assistant ke liye **alag** Telegram account use karo (userbot par restriction ka risk hota hai). Phir `python gen_session.py` chalao -> `SESSION_STRING`.
4. `cp .env.example .env` aur values bharo.

## 3. cookies.txt
1. Ek throwaway Google account use karo, main account nahi (ban ho sakta hai).
2. Private/incognito window mein YouTube login karo.
3. Usi tab mein `https://www.youtube.com/robots.txt` kholo.
4. Kisi trusted "cookies.txt" export extension (jaise Get cookies.txt LOCALLY) se youtube.com cookies Netscape format mein export karo.
5. Window turant band karo, file ko `cookies.txt` ki jagah rakho.

Cookies password jaisi hoti hain: share ya git push mat karo.

## 4. Group setup
- Bot ko group mein add karo, admin banao ("Invite Users", "Delete Messages").
- Assistant auto-join na kare to manually add karo.
- Voice Chat start karo, phir `/play song name`.

## 5. Run
Local: `python main.py`

VPS (auto-restart), `/etc/systemd/system/musicbot.service` (USER aur path badlo):

    [Unit]
    Description=Telegram Music Bot
    After=network-online.target

    [Service]
    User=USER
    WorkingDirectory=/home/USER/musicbot
    ExecStart=/home/USER/musicbot/venv/bin/python main.py
    Restart=always

    [Install]
    WantedBy=multi-user.target

Phir: `sudo systemctl enable --now musicbot`, logs: `journalctl -u musicbot -f`

## Dhyan rahe
- Controls group ka har member use kar sakta hai.
- Queue memory mein hai; restart par clear ho jayegi.
- Hindi/Devanagari titles thumbnail mein sahi dikhane ke liye Devanagari support wala bold font `font.ttf` naam se folder mein rakho.
- YouTube datacenter IPs ko block kar sakta hai, aur iske Terms downloading ko restrict karte hain; apne risk par use karo.
