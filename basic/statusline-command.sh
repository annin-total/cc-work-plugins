#!/bin/sh
input=$(cat)

# --- model ---
model=$(echo "$input" | jq -r '.model.display_name // ""')

# --- reasoning effort ---
# models with "1M context" -> "(1M - <effort>)", others -> "(<effort>)"
effort=$(echo "$input" | jq -r '.effort.level // ""')
if [ -n "$effort" ]; then
  case "$model" in
    *"1M context"*)
      model=$(echo "$model" | sed "s/1M context/1M - ${effort}/")
      ;;
    *)
      model="${model} (${effort})"
      ;;
  esac
fi

# --- folder ---
dir=$(echo "$input" | jq -r '.workspace.current_dir // .cwd // ""')
dir_name=$(basename "$dir")

# --- worktree ---
worktree=$(echo "$input" | jq -r '.worktree.name // empty')

# --- git branch ---
branch=""
changes_str=""
if [ -d "${dir}/.git" ] || git -C "$dir" rev-parse --git-dir > /dev/null 2>&1; then
  branch=$(git -C "$dir" symbolic-ref --short HEAD 2>/dev/null || git -C "$dir" rev-parse --short HEAD 2>/dev/null)

  # --- determine base branch: prefer the branch this one was created from
  # (found via the reflog "Created from" entry recorded at branch creation),
  # falling back to the repo's default branch if that source branch is gone ---
  default_branch=$(git -C "$dir" symbolic-ref refs/remotes/origin/HEAD 2>/dev/null | sed 's@^refs/remotes/origin/@@')
  [ -z "$default_branch" ] && default_branch="main"

  base_branch=""
  fork_commit=$(git -C "$dir" reflog show "$branch" 2>/dev/null | grep 'branch: Created from' | tail -1 | awk '{print $1}')
  [ -n "$fork_commit" ] && fork_commit=$(git -C "$dir" rev-parse "$fork_commit" 2>/dev/null)
  if [ -n "$fork_commit" ]; then
    for cand in $(git -C "$dir" for-each-ref --format='%(refname:short)' refs/heads 2>/dev/null); do
      [ "$cand" = "$branch" ] && continue
      mb=$(git -C "$dir" merge-base "$cand" "$branch" 2>/dev/null)
      if [ -n "$mb" ] && [ "$mb" = "$fork_commit" ]; then
        base_branch="$cand"
        break
      fi
    done
    if [ -z "$base_branch" ]; then
      for cand in $(git -C "$dir" for-each-ref --format='%(refname:short)' refs/remotes 2>/dev/null); do
        case "$cand" in
          */HEAD|"origin/${branch}") continue ;;
        esac
        mb=$(git -C "$dir" merge-base "$cand" "$branch" 2>/dev/null)
        if [ -n "$mb" ] && [ "$mb" = "$fork_commit" ]; then
          base_branch="$cand"
          break
        fi
      done
    fi
  fi
  [ -z "$base_branch" ] && base_branch="$default_branch"

  # --- branch changes (vs base branch merge-base) ---
  merge_base=$(git -C "$dir" merge-base "$base_branch" HEAD 2>/dev/null)
  if [ -n "$merge_base" ]; then
    shortstat=$(git -C "$dir" diff --shortstat "$merge_base" HEAD 2>/dev/null)
    added=$(echo "$shortstat" | sed -n 's/.*, \([0-9]*\) insertion.*/\1/p')
    removed=$(echo "$shortstat" | sed -n 's/.*, \([0-9]*\) deletion.*/\1/p')
    [ -z "$added" ] && added=0
    [ -z "$removed" ] && removed=0
    if [ "$added" -gt 0 ] || [ "$removed" -gt 0 ]; then
      changes_str="(+${added}, -${removed})"
    fi
  fi
fi

# --- usage stats (5h / 7d); rate_limits is absent until the first API response ---
five_h=$(echo "$input" | jq -r '.rate_limits.five_hour.used_percentage // empty | round')
seven_d=$(echo "$input" | jq -r '.rate_limits.seven_day.used_percentage // empty | round')
five_h_reset=$(echo "$input" | jq -r '.rate_limits.five_hour.resets_at // empty')
seven_d_reset=$(echo "$input" | jq -r '.rate_limits.seven_day.resets_at // empty')

# --- session-wide edit line count (this Claude Code session, not git) ---
edit_str=""
session_added=$(echo "$input" | jq -r '.cost.total_lines_added // empty')
session_removed=$(echo "$input" | jq -r '.cost.total_lines_removed // empty')
if [ -n "$session_added" ] && [ -n "$session_removed" ]; then
  edit_str="(+${session_added}, -${session_removed})"
fi

# --- compute_delta: given a reset time in Unix epoch seconds, returns human-readable time until reset ---
compute_delta() {
  now_epoch=$(date -u "+%s")
  diff=$(( $1 - now_epoch ))
  if [ "$diff" -le 0 ]; then echo "now"; return; fi
  days=$(( diff / 86400 ))
  hours=$(( (diff % 86400) / 3600 ))
  minutes=$(( (diff % 3600) / 60 ))
  if [ "$days" -gt 0 ]; then
    echo "${days}d ${hours}h"
  elif [ "$hours" -gt 0 ]; then
    echo "${hours}h ${minutes}m"
  else
    echo "${minutes}m"
  fi
}

# --- format_tokens: N -> "138k" or, at 1,000,000+, "1M" ---
format_tokens() {
  n=$1
  if [ "$n" -ge 1000000 ]; then
    echo "$((n / 1000000))M"
  else
    echo "$((n / 1000))k"
  fi
}

# --- context window ---
used=$(echo "$input" | jq -r '.context_window.used_percentage // empty')
ctx_str=""
ctx_tokens_str=""
if [ -n "$used" ]; then
  used_int=$(printf "%.0f" "$used")
  ctx_str="${used_int}%"
  ctx_used=$(echo "$input" | jq -r '(.context_window.current_usage.cache_read_input_tokens + .context_window.current_usage.cache_creation_input_tokens + .context_window.current_usage.input_tokens + .context_window.current_usage.output_tokens) // empty' 2>/dev/null)
  ctx_total=$(echo "$input" | jq -r '.context_window.context_window_size // empty' 2>/dev/null)
  if [ -n "$ctx_used" ] && [ -n "$ctx_total" ]; then
    ctx_tokens_str="$(format_tokens "$ctx_used")/$(format_tokens "$ctx_total")"
  fi
fi

# --- assemble output (Everforest-inspired: 4 accents + 2-tone muted grey) ---
ORANGE="230;152;117"   # model / effort
BLUE="127;187;179"     # dir
PURPLE="160;138;205"   # branch
AQUA="131;192;146"     # worktree
GREY="178;200;186"     # muted base tone (labels/values, separators)
GREY_DIM="145;158;147" # muted secondary tone (parenthetical detail)
SEP="\033[38;2;${GREY}m · \033[0m"

# line 1: model | dir · branch [worktree] (branch-diff)
printf "\033[1m\033[38;2;%sm%s\033[22m\033[0m" "$ORANGE" "$model"
printf "\033[38;2;%sm | \033[0m" "$GREY"
printf "\033[1m\033[38;2;%sm%s\033[22m\033[0m" "$BLUE" "$dir_name"
if [ -n "$branch" ]; then
  printf "%b" "$SEP"
  printf "\033[1m\033[38;2;%sm%s\033[22m\033[0m" "$PURPLE" "$branch"
  [ -n "$worktree" ] && printf " \033[1m\033[38;2;%sm[%s]\033[22m\033[0m" "$AQUA" "$worktree"
  [ -n "$changes_str" ] && printf " \033[38;2;%sm%s\033[0m" "$GREY_DIM" "$changes_str"
fi

# line 2: edit · ctx | 5h · 7d
printf "\n"
usage_started=""
if [ -n "$edit_str" ]; then
  printf "\033[38;2;%smedit %s\033[0m" "$GREY" "$edit_str"
  usage_started=1
fi
if [ -n "$ctx_str" ]; then
  [ -n "$usage_started" ] && printf "%b" "$SEP"
  printf "\033[38;2;%smctx %s\033[0m" "$GREY" "$ctx_str"
  [ -n "$ctx_tokens_str" ] && printf " \033[38;2;%sm(%s)\033[0m" "$GREY_DIM" "$ctx_tokens_str"
  usage_started=1
fi
if [ -n "$five_h" ]; then
  [ -n "$usage_started" ] && printf "\033[38;2;%sm | \033[0m" "$GREY"
  printf "\033[38;2;%sm5h %s%%\033[0m" "$GREY" "$five_h"
  if [ -n "$five_h_reset" ]; then
    delta=$(compute_delta "$five_h_reset")
    [ -n "$delta" ] && printf " \033[38;2;%sm(%s)\033[0m" "$GREY_DIM" "$delta"
  fi
  usage_started=1
fi
if [ -n "$seven_d" ]; then
  [ -n "$five_h" ] && printf "%b" "$SEP"
  printf "\033[38;2;%sm7d %s%%\033[0m" "$GREY" "$seven_d"
  if [ -n "$seven_d_reset" ]; then
    delta=$(compute_delta "$seven_d_reset")
    [ -n "$delta" ] && printf " \033[38;2;%sm(%s)\033[0m" "$GREY_DIM" "$delta"
  fi
fi
