#!/usr/bin/env bash
# 微信桥接收件箱监视：每 15 秒查一次 inbox/ 有没有 received 状态的新消息。
# 有新消息 → wake，唤醒 worker 执行任务；没有 → silent。
# 只读本地文件，不含任何凭证，不调微信接口。
#
# 注意：本文件只是准备，登录成功后才由主聊天注册并启用。
# 想让某条已唤醒过的消息重新唤醒，删掉 ~/hooks/state/wechat-inbox-watch/woken.txt 里那一行即可。
set -euo pipefail
source "$HATCH_HOOK_RUNTIME"

BRIDGE_DIR="$HOME/workspace/wechat-bridge"
# hook 驱动拉消息（2026-12-24）：每轮带新鲜代理环境跑单轮长轮询，
# 替代 systemd 常驻 serve（代理密码约 1 分钟过期，常驻必 407）。
if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
  (cd "$BRIDGE_DIR" && timeout 300 .venv/bin/python bridge.py poll-loop --seconds 240) >/dev/null 2>&1 || log "poll-loop failed" '{}'
fi
# 发送也走 hook（2026-12-24 教训：只改收不改发，worker 环境代理是死的，回复 407 发不出）。
if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
  for f in "$BRIDGE_DIR"/outbox/*.txt; do
    [[ -e "$f" ]] || continue
    mid="$(basename "$f" .txt)"
    st="$("$BRIDGE_DIR/.venv/bin/python" -c "import json,sys; d=json.load(open(sys.argv[1])); print(d.get(sys.argv[2],{}).get('status',''))" "$BRIDGE_DIR/state/status.json" "$mid" 2>/dev/null || echo '')"
    if [[ "$st" == "pending-send" || "$st" == "executing" ]]; then
      (cd "$BRIDGE_DIR" && timeout 40 .venv/bin/python bridge.py send-once "$mid") >/dev/null 2>&1 || log "send-once failed $mid" '{}'
    fi
  done
fi
STATUS_FILE="$BRIDGE_DIR/state/status.json"
STATE_DIR="$HOME/hooks/state/wechat-inbox-watch"
WOKEN_FILE="$STATE_DIR/woken.txt"
mkdir -p "$STATE_DIR"
touch "$WOKEN_FILE"

if [[ ! -f "$STATUS_FILE" ]]; then
  silent "no status file yet"
  exit 0
fi

# 列出状态为 received 的消息 ID（每行一个）
RECEIVED="$("$BRIDGE_DIR/.venv/bin/python" - "$STATUS_FILE" <<'EOF'
import json, sys
try:
    data = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    data = {}
for mid, entry in data.items():
    if isinstance(entry, dict) and entry.get("status") == "received":
        print(mid)
EOF
)"

NEW_IDS=()
while IFS= read -r mid; do
  [[ -z "$mid" ]] && continue
  if ! grep -qxF "$mid" "$WOKEN_FILE"; then
    NEW_IDS+=("$mid")
  fi
done <<< "$RECEIVED"

if [[ ${#NEW_IDS[@]} -eq 0 ]]; then
  silent "no new received messages"
  exit 0
fi

# 干跑不消费检测结果：只在正式运行时记录已唤醒
if [[ "${HATCH_HOOK_DRY_RUN:-0}" != "1" ]]; then
  printf '%s\n' "${NEW_IDS[@]}" >> "$WOKEN_FILE"
fi

# 拼 JSON 数组作 wake 载荷
PAYLOAD="$("$BRIDGE_DIR/.venv/bin/python" -c 'import json,sys; print(json.dumps({"message_ids": sys.argv[1:]}, ensure_ascii=False))' "${NEW_IDS[@]}")"
log "new received messages" "$PAYLOAD"
wake "wechat inbox has ${#NEW_IDS[@]} new received message(s)" "$PAYLOAD"
