# ~/.profile — managed by dotfiles (asahi/stow/shell).
# Read by greetd (source_profile) right before it starts the niri session, and by sh logins.
# niri-session imports this environment into systemd --user, which would otherwise drop the
# ~/.local/bin that environment.d adds. bash logins read ~/.bash_profile, zsh ~/.zprofile.
case ":$PATH:" in
    *":$HOME/.local/bin:"*) ;;
    *) PATH="$HOME/.local/bin:$PATH" ;;
esac
export PATH
