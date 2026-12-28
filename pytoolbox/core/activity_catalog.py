"""Built-in knowledge of common apps and sites for ``pytime auto``.

One entry per app: what it is, every window class it's known to report, and
the suffix it appends to window titles. Classes are lowercase and cover the
X11 ``WM_CLASS``, the Wayland app id and the Flatpak id where they differ; an
id that turns out to be wrong only means that entry never matches, so they
are listed generously. ``pytime auto probe`` shows the real class of any
window, and ``~/.pytime/rules.json`` adds to (never replaces) this catalog.

Kinds:

- ``editor``   titles parsed for a file and a project
- ``terminal`` the running program and directory read from /proc
- ``browser``  tab titles parsed for a site or repository
- ``app``      recorded under the app's name; ``project`` attributes all of
               its time to one project, for apps whose titles say nothing
               about which of your projects the work was for (chat, AI, mail)

Categories describe what the time was spent on, independent of the window
kind: development, ai, documents, communication, media, system, browsing, other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

KINDS = ("editor", "terminal", "browser", "app")
CATEGORIES = (
    "development",
    "ai",
    "documents",
    "communication",
    "media",
    "system",
    "browsing",
    "other",
)
DEFAULT_CATEGORY_BY_KIND = {
    "editor": "development",
    "terminal": "development",
    "browser": "browsing",
    "app": "other",
}


@dataclass(frozen=True)
class SiteRule:
    project: str
    category: str


@dataclass(frozen=True)
class App:
    name: str
    kind: str
    classes: tuple[str, ...]
    project: str = ""
    suffixes: tuple[str, ...] = ()
    #: Password managers and the like: time counts, nothing from the title is kept.
    redact: bool = False
    category: str = "other"


def _app(name, kind, *classes, project="", suffixes=(), redact=False, category=None) -> App:
    if category is None:
        category = DEFAULT_CATEGORY_BY_KIND.get(kind, "other")
    return App(name, kind, tuple(classes), project, tuple(suffixes), redact, category)


APPS: tuple[App, ...] = (
    # --- Editors and IDEs --------------------------------------------------
    _app("VS Code", "editor", "code", "code-url-handler", "com.visualstudio.code", "com.microsoft.vscode",
         "visual-studio-code", suffixes=("visual studio code",)),
    _app("VS Code Insiders", "editor", "code - insiders", "code-insiders",
         suffixes=("visual studio code - insiders",)),
    _app("VS Code (OSS)", "editor", "code - oss", "code-oss", "com.visualstudio.code-oss",
         suffixes=("code - oss",)),
    _app("VSCodium", "editor", "codium", "vscodium", "com.vscodium.codium", suffixes=("vscodium",)),
    _app("Cursor", "editor", "cursor", "cursor-url-handler", suffixes=("cursor",)),
    _app("Windsurf", "editor", "windsurf", suffixes=("windsurf",)),
    _app("Zed", "editor", "zed", "dev.zed.zed", "dev.zed.zed-preview", suffixes=("zed",)),
    _app("PyCharm", "editor", "jetbrains-pycharm", "pycharm",
         suffixes=("pycharm professional edition", "pycharm")),
    _app("PyCharm CE", "editor", "jetbrains-pycharm-ce", "com.jetbrains.pycharm-community",
         suffixes=("pycharm community edition",)),
    _app("IntelliJ IDEA", "editor", "jetbrains-idea", "idea", "com.jetbrains.intellij-idea-ultimate",
         suffixes=("intellij idea ultimate edition", "intellij idea")),
    _app("IntelliJ IDEA CE", "editor", "jetbrains-idea-ce", "com.jetbrains.intellij-idea-community",
         suffixes=("intellij idea community edition",)),
    _app("WebStorm", "editor", "jetbrains-webstorm", "webstorm", suffixes=("webstorm",)),
    _app("GoLand", "editor", "jetbrains-goland", "goland", suffixes=("goland",)),
    _app("CLion", "editor", "jetbrains-clion", "clion", suffixes=("clion",)),
    _app("Rider", "editor", "jetbrains-rider", "rider", suffixes=("rider",)),
    _app("PhpStorm", "editor", "jetbrains-phpstorm", "phpstorm", suffixes=("phpstorm",)),
    _app("RubyMine", "editor", "jetbrains-rubymine", "rubymine", suffixes=("rubymine",)),
    _app("RustRover", "editor", "jetbrains-rustrover", "rustrover", suffixes=("rustrover",)),
    _app("DataGrip", "editor", "jetbrains-datagrip", "datagrip", suffixes=("datagrip",)),
    _app("DataSpell", "editor", "jetbrains-dataspell", "dataspell", suffixes=("dataspell",)),
    _app("Android Studio", "editor", "jetbrains-studio", "android-studio", "com.google.androidstudio",
         suffixes=("android studio",)),
    _app("Sublime Text", "editor", "sublime_text", "sublime-text", "com.sublimetext.three",
         suffixes=("sublime text",)),
    _app("Kate", "editor", "kate", "org.kde.kate", suffixes=("kate",)),
    _app("KWrite", "editor", "kwrite", "org.kde.kwrite", suffixes=("kwrite",)),
    _app("Text Editor", "editor", "org.gnome.texteditor", "gnome-text-editor", suffixes=("text editor",)),
    _app("gedit", "editor", "gedit", "org.gnome.gedit", suffixes=("gedit",)),
    _app("Geany", "editor", "geany", "org.geany.geany", suffixes=("geany",)),
    _app("Emacs", "editor", "emacs", "org.gnu.emacs"),
    _app("Vim", "editor", "vim", "gvim"),
    _app("Neovim", "editor", "nvim", "neovide", "neovim-qt", "nvim-qt"),
    _app("Lapce", "editor", "lapce", "dev.lapce.lapce", suffixes=("lapce",)),
    _app("Helix", "editor", "helix"),
    _app("Eclipse", "editor", "eclipse", "org.eclipse.java", suffixes=("eclipse ide", "eclipse")),
    _app("NetBeans", "editor", "apache netbeans", "netbeans", "org.apache.netbeans",
         suffixes=("apache netbeans",)),
    _app("Qt Creator", "editor", "qtcreator", "org.qt-project.qtcreator", suffixes=("qt creator",)),
    _app("KDevelop", "editor", "kdevelop", "org.kde.kdevelop", suffixes=("kdevelop",)),
    _app("GNOME Builder", "editor", "org.gnome.builder", "gnome-builder", suffixes=("builder",)),
    _app("Spyder", "editor", "spyder", "org.spyder_ide.spyder"),
    _app("RStudio", "editor", "rstudio", suffixes=("rstudio",)),
    _app("Arduino IDE", "editor", "arduino ide", "arduino-ide", "cc.arduino.ide2"),
    _app("Godot", "editor", "godot", "org.godotengine.godot", suffixes=("godot engine",)),
    _app("Unity", "editor", "unity", "unityhub"),
    _app("Typora", "editor", "typora", "abnerworks.typora", suffixes=("typora",), category="documents"),

    # --- Terminals -----------------------------------------------------------
    _app("Terminal", "terminal", "gnome-terminal-server", "gnome-terminal", "org.gnome.terminal"),
    _app("Console", "terminal", "org.gnome.console", "kgx"),
    _app("Ptyxis", "terminal", "org.gnome.ptyxis", "ptyxis", "app.devsuite.ptyxis"),
    _app("Konsole", "terminal", "konsole", "org.kde.konsole"),
    _app("Yakuake", "terminal", "yakuake", "org.kde.yakuake"),
    _app("Kitty", "terminal", "kitty"),
    _app("Alacritty", "terminal", "alacritty", "org.alacritty.alacritty"),
    _app("WezTerm", "terminal", "wezterm", "org.wezfurlong.wezterm", "wezterm-gui"),
    _app("Ghostty", "terminal", "ghostty", "com.mitchellh.ghostty"),
    _app("Foot", "terminal", "foot", "footclient"),
    _app("Tilix", "terminal", "tilix", "com.gexperts.tilix"),
    _app("Terminator", "terminal", "terminator"),
    _app("Guake", "terminal", "guake"),
    _app("Tilda", "terminal", "tilda"),
    _app("Black Box", "terminal", "com.raggesilver.blackbox", "blackbox"),
    _app("Warp", "terminal", "dev.warp.warp", "warp", "warp-terminal"),
    _app("Tabby", "terminal", "tabby"),
    _app("Hyper", "terminal", "hyper"),
    _app("Wave", "terminal", "waveterm", "wave"),
    _app("Rio", "terminal", "rio"),
    _app("Contour", "terminal", "contour", "org.contourterminal.contour"),
    _app("Xfce Terminal", "terminal", "xfce4-terminal"),
    _app("MATE Terminal", "terminal", "mate-terminal"),
    _app("LXTerminal", "terminal", "lxterminal"),
    _app("QTerminal", "terminal", "qterminal"),
    _app("Deepin Terminal", "terminal", "deepin-terminal"),
    _app("Terminology", "terminal", "terminology"),
    _app("Sakura", "terminal", "sakura"),
    _app("cool-retro-term", "terminal", "cool-retro-term"),
    _app("XTerm", "terminal", "xterm", "uxterm"),
    _app("urxvt", "terminal", "urxvt", "urxvt256c", "rxvt"),
    _app("st", "terminal", "st", "st-256color"),

    # --- Browsers ------------------------------------------------------------
    _app("Chrome", "browser", "google-chrome", "google-chrome-beta", "google-chrome-unstable",
         "com.google.chrome", suffixes=("google chrome",)),
    _app("Chromium", "browser", "chromium", "chromium-browser", "org.chromium.chromium", suffixes=("chromium",)),
    _app("Firefox", "browser", "firefox", "firefox-esr", "org.mozilla.firefox", "firefox_firefox", "navigator",
         suffixes=("mozilla firefox", "firefox")),
    _app("Firefox Developer Edition", "browser", "firefoxdeveloperedition", "firefox-developer-edition",
         "firefox-aurora", suffixes=("firefox developer edition",)),
    _app("Firefox Nightly", "browser", "firefox-nightly", "org.mozilla.firefox.nightly",
         suffixes=("firefox nightly",)),
    _app("LibreWolf", "browser", "librewolf", "io.gitlab.librewolf-community", suffixes=("librewolf",)),
    _app("Floorp", "browser", "floorp", "one.ablaze.floorp", suffixes=("floorp",)),
    _app("Zen", "browser", "zen", "zen-alpha", "zen-browser", "app.zen_browser.zen",
         suffixes=("zen browser", "zen")),
    _app("Waterfox", "browser", "waterfox", suffixes=("waterfox",)),
    _app("Mullvad Browser", "browser", "mullvad browser", "mullvad-browser", suffixes=("mullvad browser",)),
    _app("Tor Browser", "browser", "tor browser", "torbrowser", suffixes=("tor browser",)),
    _app("Brave", "browser", "brave-browser", "brave-browser-beta", "com.brave.browser", suffixes=("brave",)),
    _app("Edge", "browser", "microsoft-edge", "microsoft-edge-beta", "microsoft-edge-dev", "com.microsoft.edge",
         suffixes=("microsoft edge",)),
    _app("Opera", "browser", "opera", "com.opera.opera", suffixes=("opera",)),
    _app("Vivaldi", "browser", "vivaldi-stable", "vivaldi", "com.vivaldi.vivaldi", suffixes=("vivaldi",)),
    _app("Thorium", "browser", "thorium-browser", suffixes=("thorium",)),
    _app("qutebrowser", "browser", "qutebrowser", "org.qutebrowser.qutebrowser", suffixes=("qutebrowser",)),
    _app("Falkon", "browser", "falkon", "org.kde.falkon", suffixes=("falkon",)),
    _app("GNOME Web", "browser", "epiphany", "org.gnome.epiphany"),

    # --- AI assistants (their titles never say which project) ----------------
    _app("Claude", "app", "com.anthropic.claude", "claude", "claude-desktop", project="Claude", category="ai"),
    _app("ChatGPT", "app", "chatgpt", "com.openai.chatgpt", project="ChatGPT", category="ai"),
    _app("Jan", "app", "jan", "ai.jan.jan", project="Jan", category="ai"),
    _app("LM Studio", "app", "lm studio", "lm-studio", project="LM Studio", category="ai"),
    _app("OpenCode", "app", "ai.opencode.desktop", project="OpenCode", category="ai"),

    # --- Chat, meetings, mail ------------------------------------------------
    _app("Slack", "app", "slack", "com.slack.slack", project="Slack", category="communication"),
    _app("Discord", "app", "discord", "com.discordapp.discord", "vesktop", "dev.vencord.vesktop", "webcord",
         project="Discord", category="communication"),
    _app("Telegram", "app", "telegramdesktop", "telegram-desktop", "org.telegram.desktop", project="Telegram",
         category="communication"),
    _app("Signal", "app", "signal", "signal desktop", "org.signal.signal", project="Signal",
         category="communication"),
    _app("Element", "app", "element", "im.riot.riot", project="Element", category="communication"),
    _app("Mattermost", "app", "mattermost", "com.mattermost.desktop", project="Mattermost",
         category="communication"),
    _app("Zulip", "app", "zulip", "org.zulip.zulip", project="Zulip", category="communication"),
    _app("Rocket.Chat", "app", "rocket.chat", "chat.rocket.rocketchat", project="Rocket.Chat",
         category="communication"),
    _app("Teams", "app", "teams-for-linux", "microsoft teams - preview", "teams", project="Teams",
         category="communication"),
    _app("Zoom", "app", "zoom", "us.zoom.zoom", project="Zoom", category="communication"),
    _app("Skype", "app", "skype", "com.skype.client", project="Skype", category="communication"),
    _app("Thunderbird", "app", "thunderbird", "thunderbird-esr", "org.mozilla.thunderbird",
         "net.thunderbird.thunderbird", project="Mail", category="communication"),
    _app("Evolution", "app", "evolution", "org.gnome.evolution", project="Mail", category="communication"),
    _app("Geary", "app", "geary", "org.gnome.geary", project="Mail", category="communication"),
    _app("KMail", "app", "kmail", "org.kde.kmail2", project="Mail", category="communication"),
    _app("Calendar", "app", "org.gnome.calendar", "gnome-calendar", project="Calendar", category="documents"),

    # --- Notes and knowledge -------------------------------------------------
    _app("Obsidian", "app", "obsidian", "md.obsidian.obsidian", project="Obsidian", category="documents"),
    _app("Notion", "app", "notion", "notion-app", "notion-app-enhanced", project="Notion", category="documents"),
    _app("Logseq", "app", "logseq", "com.logseq.logseq", project="Logseq", category="documents"),
    _app("Joplin", "app", "joplin", "net.cozic.joplin_desktop", "@joplin/app-desktop", project="Joplin",
         category="documents"),
    _app("Anytype", "app", "anytype", "io.anytype.anytype", project="Anytype", category="documents"),
    _app("AppFlowy", "app", "appflowy", "io.appflowy.appflowy", project="AppFlowy", category="documents"),
    _app("Zotero", "app", "zotero", "org.zotero.zotero", project="Zotero", category="documents"),
    _app("WordCraft", "app", "ai.storyteller.wordcraft", project="WordCraft", category="documents"),

    # --- Developer tools (time shows under the app; project unknown) ---------
    _app("Postman", "app", "postman", "com.getpostman.postman", category="development"),
    _app("Insomnia", "app", "insomnia", "rest.insomnia.insomnia", category="development"),
    _app("Bruno", "app", "bruno", "com.usebruno.bruno", category="development"),
    _app("Hoppscotch", "app", "hoppscotch", "io.hoppscotch.desktop", category="development"),
    _app("DBeaver", "app", "dbeaver", "io.dbeaver.dbeavercommunity", "dbeaver-ce", category="development"),
    _app("pgAdmin", "app", "pgadmin4", "pgadmin 4", "org.pgadmin.pgadmin4", category="development"),
    _app("Beekeeper Studio", "app", "beekeeper studio", "beekeeper-studio", "io.beekeeperstudio.studio",
         category="development"),
    _app("DB Browser for SQLite", "app", "sqlitebrowser", "db browser for sqlite",
         "org.sqlitebrowser.sqlitebrowser", category="development"),
    _app("MySQL Workbench", "app", "mysql-workbench", "mysql-workbench-bin", "mysql workbench",
         category="development"),
    _app("MongoDB Compass", "app", "mongodb compass", "mongodb-compass", category="development"),
    _app("Redis Insight", "app", "redisinsight", "redis insight", "redis-insight", category="development"),
    _app("TablePlus", "app", "tableplus", category="development"),
    _app("Docker Desktop", "app", "docker desktop", "docker-desktop", category="development"),
    _app("Podman Desktop", "app", "podman desktop", "io.podman_desktop.podmandesktop", category="development"),
    _app("Lens", "app", "lens", "openlens", "freelens", "dev.k8slens.openlens", category="development"),
    _app("GitKraken", "app", "gitkraken", "com.axosoft.gitkraken", category="development"),
    _app("GitHub Desktop", "app", "github desktop", "github-desktop", "io.github.shiftey.desktop",
         category="development"),
    _app("Sublime Merge", "app", "sublime_merge", "sublime-merge", "com.sublimemerge.app",
         category="development"),
    _app("gitg", "app", "gitg", "org.gnome.gitg", category="development"),
    _app("Git Cola", "app", "git-cola", "com.github.git_cola.git-cola", category="development"),
    _app("Meld", "app", "meld", "org.gnome.meld", category="development"),
    _app("Wireshark", "app", "wireshark", "org.wireshark.wireshark", category="development"),
    _app("VirtualBox", "app", "virtualbox", "virtualbox manager", "virtualboxvm", category="development"),
    _app("Virtual Machine Manager", "app", "virt-manager", "org.virt_manager.virt-manager",
         category="development"),
    _app("Boxes", "app", "org.gnome.boxes", "gnome-boxes", category="development"),
    _app("Remmina", "app", "remmina", "org.remmina.remmina", category="development"),
    _app("FileZilla", "app", "filezilla", "org.filezillaproject.filezilla", category="development"),
    _app("Android Emulator", "app", "emulator", "qemu-system-x86_64", category="development"),
    _app("Hex", "app", "hex", category="development"),

    # --- Design and media ------------------------------------------------------
    _app("Figma", "app", "figma-linux", "io.github.figma_linux.figma_linux", category="media"),
    _app("Inkscape", "app", "inkscape", "org.inkscape.inkscape", category="media"),
    _app("GIMP", "app", "gimp", "gimp-2.10", "org.gimp.gimp", category="media"),
    _app("Krita", "app", "krita", "org.kde.krita", category="media"),
    _app("Blender", "app", "blender", "org.blender.blender", category="media"),
    _app("Spotify", "app", "spotify", "com.spotify.client", project="Spotify", category="media"),
    _app("VLC", "app", "vlc", "org.videolan.vlc", category="media"),
    _app("Videos", "app", "org.gnome.totem", "totem", "org.gnome.videos", "org.gnome.showtime",
         category="media"),

    # --- Office and files ------------------------------------------------------
    _app("LibreOffice Writer", "app", "libreoffice-writer", category="documents"),
    _app("LibreOffice Calc", "app", "libreoffice-calc", category="documents"),
    _app("LibreOffice Impress", "app", "libreoffice-impress", category="documents"),
    _app("LibreOffice", "app", "libreoffice-startcenter", "soffice", "org.libreoffice.libreoffice",
         category="documents"),
    _app("Document Viewer", "app", "evince", "org.gnome.evince", "org.gnome.papers", "papers",
         category="documents"),
    _app("Okular", "app", "okular", "org.kde.okular", category="documents"),
    _app("Files", "app", "org.gnome.nautilus", "nautilus", category="system"),
    _app("Dolphin", "app", "dolphin", "org.kde.dolphin", category="system"),
    _app("Thunar", "app", "thunar", category="system"),
    _app("Nemo", "app", "nemo", category="system"),

    # --- GNOME system utilities ----------------------------------------------
    _app("Settings", "app", "org.gnome.settings", "gnome-control-center", category="system"),
    _app("Connections", "app", "org.gnome.connections", "gnome-connections", category="system"),
    _app("Extensions", "app", "org.gnome.extensions", "gnome-extensions-app", category="system"),
    _app("Disks", "app", "org.gnome.diskutility", "org.gnome.disks", "gnome-disks", category="system"),
    _app("System Monitor", "app", "org.gnome.systemmonitor", "gnome-system-monitor", category="system"),
    _app("Software", "app", "org.gnome.software", "gnome-software", category="system"),

    # --- Password managers: counted, never described ---------------------------
    _app("KeePassXC", "app", "keepassxc", "org.keepassxc.keepassxc", redact=True, category="system"),
    _app("Bitwarden", "app", "bitwarden", "com.bitwarden.desktop", redact=True, category="system"),
    _app("1Password", "app", "1password", redact=True, category="system"),
    _app("Proton Pass", "app", "proton pass", "proton-pass", redact=True, category="system"),
    _app("Passwords and Keys", "app", "seahorse", "org.gnome.seahorse.application", redact=True,
         category="system"),
)


#: Whole-word, case-insensitive match against a browser tab's title ->
#: site rule. First match wins. GitHub, GitLab and Jira tabs are attributed to
#: their repository or project key before this table is consulted. Words
#: that are too common to identify a site on their own ("linear", "meet",
#: "zoom", "medium", "copilot") are left out on purpose.
SITES: dict[str, SiteRule] = {
    # AI assistants
    "chatgpt": SiteRule("ChatGPT", "ai"),
    "claude": SiteRule("Claude", "ai"),
    "gemini": SiteRule("Gemini", "ai"),
    "perplexity": SiteRule("Perplexity", "ai"),
    "deepseek": SiteRule("DeepSeek", "ai"),
    "grok": SiteRule("Grok", "ai"),
    "hugging face": SiteRule("Hugging Face", "ai"),
    "opencode": SiteRule("OpenCode", "ai"),
    # Code hosting and review
    "github": SiteRule("GitHub", "development"),
    "gitlab": SiteRule("GitLab", "development"),
    "bitbucket": SiteRule("Bitbucket", "development"),
    "gitea": SiteRule("Gitea", "development"),
    "codeberg": SiteRule("Codeberg", "development"),
    "sourcegraph": SiteRule("Sourcegraph", "development"),
    # Q&A and documentation
    "stack overflow": SiteRule("Stack Overflow", "development"),
    "stack exchange": SiteRule("Stack Exchange", "development"),
    "mdn": SiteRule("MDN", "development"),
    "devdocs": SiteRule("DevDocs", "development"),
    "read the docs": SiteRule("Read the Docs", "development"),
    "go packages": SiteRule("Go Packages", "development"),
    "pypi": SiteRule("PyPI", "development"),
    "npm": SiteRule("npm", "development"),
    "crates.io": SiteRule("crates.io", "development"),
    "rubygems": SiteRule("RubyGems", "development"),
    "docker hub": SiteRule("Docker Hub", "development"),
    # Cloud, CI and monitoring
    "google cloud": SiteRule("Google Cloud", "development"),
    "azure": SiteRule("Azure", "development"),
    "vercel": SiteRule("Vercel", "development"),
    "netlify": SiteRule("Netlify", "development"),
    "cloudflare": SiteRule("Cloudflare", "development"),
    "digitalocean": SiteRule("DigitalOcean", "development"),
    "heroku": SiteRule("Heroku", "development"),
    "supabase": SiteRule("Supabase", "development"),
    "firebase": SiteRule("Firebase", "development"),
    "sentry": SiteRule("Sentry", "development"),
    "grafana": SiteRule("Grafana", "development"),
    "datadog": SiteRule("Datadog", "development"),
    "kibana": SiteRule("Kibana", "development"),
    "jenkins": SiteRule("Jenkins", "development"),
    "circleci": SiteRule("CircleCI", "development"),
    "portainer": SiteRule("Portainer", "development"),
    # Notebooks and data
    "jupyterlab": SiteRule("Jupyter", "development"),
    "jupyter notebook": SiteRule("Jupyter", "development"),
    "colab": SiteRule("Colab", "development"),
    "kaggle": SiteRule("Kaggle", "development"),
    # Planning, docs and design
    "jira": SiteRule("Jira", "development"),
    "linear.app": SiteRule("Linear", "development"),
    "confluence": SiteRule("Confluence", "documents"),
    "notion": SiteRule("Notion", "documents"),
    "trello": SiteRule("Trello", "documents"),
    "clickup": SiteRule("ClickUp", "documents"),
    "excalidraw": SiteRule("Excalidraw", "documents"),
    "miro": SiteRule("Miro", "documents"),
    "figma": SiteRule("Figma", "media"),
    "canva": SiteRule("Canva", "media"),
    "google docs": SiteRule("Google Docs", "documents"),
    "google sheets": SiteRule("Google Sheets", "documents"),
    "google slides": SiteRule("Google Slides", "documents"),
    "google drive": SiteRule("Google Drive", "documents"),
    "google calendar": SiteRule("Google Calendar", "documents"),
    "google translate": SiteRule("Google Translate", "documents"),
    # Communication
    "gmail": SiteRule("Gmail", "communication"),
    "outlook": SiteRule("Outlook", "communication"),
    "slack": SiteRule("Slack", "communication"),
    "discord": SiteRule("Discord", "communication"),
    "microsoft teams": SiteRule("Teams", "communication"),
    "whatsapp": SiteRule("WhatsApp", "communication"),
    "telegram": SiteRule("Telegram", "communication"),
    "linkedin": SiteRule("LinkedIn", "communication"),
    # Media and social
    "youtube": SiteRule("YouTube", "media"),
    "facebook": SiteRule("Facebook", "media"),
    "instagram": SiteRule("Instagram", "media"),
    "twitter": SiteRule("Twitter", "media"),
    "tiktok": SiteRule("TikTok", "media"),
    "netflix": SiteRule("Netflix", "media"),
    "twitch": SiteRule("Twitch", "media"),
    "pinterest": SiteRule("Pinterest", "media"),
    # Learning and reading
    "wikipedia": SiteRule("Wikipedia", "other"),
    "dev community": SiteRule("DEV", "development"),
    "hacker news": SiteRule("Hacker News", "other"),
    "reddit": SiteRule("Reddit", "other"),
    "leetcode": SiteRule("LeetCode", "development"),
    "hackerrank": SiteRule("HackerRank", "development"),
    "coursera": SiteRule("Coursera", "documents"),
    "udemy": SiteRule("Udemy", "documents"),
    # Search and shopping
    "bing": SiteRule("Bing", "browsing"),
    "duckduckgo": SiteRule("DuckDuckGo", "browsing"),
    "amazon": SiteRule("Amazon", "other"),
}


def classes_of(kind: str) -> set[str]:
    return {cls for app in APPS if app.kind == kind for cls in app.classes}


def labels() -> dict[str, str]:
    return {cls: app.name for app in APPS for cls in app.classes}


def app_projects() -> dict[str, str]:
    return {cls: app.project for app in APPS if app.project for cls in app.classes}


def app_categories() -> dict[str, str]:
    return {cls: app.category for app in APPS for cls in app.classes}


def site_project_categories() -> dict[str, str]:
    return {rule.project: rule.category for rule in SITES.values()}


def category_for_stored_app(app: str) -> Optional[str]:
    """Category for a stored app label or raw window class, case-insensitively."""
    key = (app or "").strip().lower()
    if not key:
        return None
    for entry in APPS:
        if key == entry.name.lower() or key in entry.classes:
            return entry.category
    return None


def redacted_classes() -> set[str]:
    return {cls for app in APPS if app.redact for cls in app.classes}


def title_suffixes() -> tuple[str, ...]:
    """Every app-name suffix, longest first so "firefox developer edition" beats "firefox"."""
    suffixes = {suffix for app in APPS for suffix in app.suffixes}
    return tuple(sorted(suffixes, key=len, reverse=True))
