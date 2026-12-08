# ~/.zprofile: login zsh. Managed by dotfiles (asahi/stow/shell).
# Environment only. This never starts the compositor: the greeter launches niri.
# The session environment lives in ~/.config/environment.d (stow package "session").

typeset -U PATH path
path=("$HOME/.local/bin" $path)
export PATH

# Fallbacks for TTY/SSH logins, which don't get environment.d.
export EDITOR="${EDITOR:-nano}"
if [[ -z $SSH_AUTH_SOCK && -S ${XDG_RUNTIME_DIR:-/nonexistent}/ssh-agent.socket ]]; then
  export SSH_AUTH_SOCK="$XDG_RUNTIME_DIR/ssh-agent.socket"   # systemd user ssh-agent.socket
fi
