# ~/.zshrc: interactive zsh. Managed by dotfiles (asahi/stow/shell).
# Ported from the owner's old home/.zshrc: Oh-My-Zsh (git plugin only) + starship +
# eza/bat aliases + fastfetch + zoxide as cd. No syntax-highlighting/autosuggestions,
# no history tweaks beyond the OMZ defaults (the owner never used them).
# Environment (EDITOR, TERMINAL, SSH_AUTH_SOCK, ...) comes from ~/.config/environment.d.

# ── PATH: ~/.local/bin first (Claude Code, gh), no duplicates ─────────────────
typeset -U PATH path
path=("$HOME/.local/bin" $path)
export PATH

# ── Oh My Zsh (cloned by hand into ~/.oh-my-zsh) ─────────────────────────────
export ZSH="$HOME/.oh-my-zsh"
ZSH_THEME=""                         # disabled: starship draws the prompt
zstyle ':omz:update' mode disabled   # no automatic updates
plugins=(git)

if [[ -r "$ZSH/oh-my-zsh.sh" ]]; then
  source "$ZSH/oh-my-zsh.sh"
else
  # OMZ not cloned yet: still get completion.
  autoload -Uz compinit && compinit
fi

# ── aliases (after OMZ, so they override its git plugin) ──────────────────────
alias zshconfig='${EDITOR:-nano} ~/.zshrc'
alias ohmyzsh='thunar "$ZSH" &>/dev/null &!'

# ls
alias l='ls -lh'
alias ll='ls -lah'
alias la='ls -A'
alias lm='command ls -m --color=auto'   # comma list is GNU ls only (eza -m means --modified)
alias lr='ls -R'
alias lg='ls -l --group-directories-first'

# git
alias gcl='git clone --depth 1'
alias gi='git init'
alias ga='git add'
alias gc='git commit -m'
alias gp='git push'

# ── modern cli tools ──────────────────────────────────────────────────────────
# eza (better ls)
if (( $+commands[eza] )); then
  alias ls='eza --icons --group-directories-first'
  alias l='eza -lh --icons --group-directories-first'
  alias ll='eza -lah --icons --group-directories-first'
  alias la='eza -a --icons --group-directories-first'
  alias lt='eza --tree --icons --level=2'
  alias lg='eza -lh --icons --git --group-directories-first'
fi

# bat (better cat); colours come from ~/.config/bat/config (--theme=ansi)
if (( $+commands[bat] )); then
  alias cat='bat --style=plain'
  alias catt='bat'
  export MANPAGER="sh -c 'col -bx | bat -l man -p'"
  export MANROFFOPT='-c'   # groff >= 1.23 emits SGR escapes that col -bx would leave as junk
fi

# ── prompt ────────────────────────────────────────────────────────────────────
if (( $+commands[starship] )); then
  eval "$(starship init zsh)"
fi

# ── fastfetch on every new terminal ──────────────────────────────────────────
# Only a real interactive terminal: not tmux, not a pipe/no-tty shell, not a
# Claude Code tool shell (CLAUDECODE=1), not a dumb terminal.
if (( $+commands[fastfetch] )) && [[ -o interactive && -t 1 && -z $TMUX \
      && -z $CLAUDECODE && $TERM != dumb ]]; then
  fastfetch
fi

# ── zoxide as cd: must stay the very last thing in this file ─────────────────
export _ZO_DOCTOR=0   # no false "configuration issue" warning in tool-spawned shells
if (( $+commands[zoxide] )); then
  eval "$(zoxide init zsh --cmd cd)"
fi
