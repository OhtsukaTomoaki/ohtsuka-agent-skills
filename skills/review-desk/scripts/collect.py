"""レビューに関する自分の手番を GitHub から集め、3レーンに仕分けて JSON で出す。

レーンは「読む」「返す」「出す」の3つで、どれもレビューの滞留を自分が作っている状態を指す。

  読む  他者の PR のレビュアーに指名されている
  返す  自分の PR に指摘が来ていて、最後の発言が相手側で止まっている
  出す  自分の PR がレビューに出ていない（draft のまま、または依頼未送付）

レビューの手番ではないが、自分の PR を全件見渡すために次の2レーンも出す。
これが無いと、CI の通らない draft と approve 済みの PR がどこにも出ずに黙って落ちていた。

  作業中  自分の draft で、CI が失敗または実行中のもの
  後続    approve 済みで、マージ（ユーザーが行う）やデプロイなどの後続作業が残るもの

  待ち    自分の PR で、レビュアーの返事を待っているもの（催促するかを判断するため一覧で出す）

「返す」で未解決スレッドの件数をそのまま使ってはいけない。解決の操作は指摘した側が行うため、
自分が返信済みのスレッドも未解決のまま残り、件数で判定すると誤検知になる。
そのため各スレッドの最後の発言者を見て、自分以外のときだけ「返す」に入れる。

人間のレビュアーが approve したあとに AI の指摘だけが残っている PR も「返す」から外し、「後続」に入れる。
返信しなくてもマージは止まらないが、マージやリリースの手番は残るためである。対象のアカウントは
AI_REVIEWERS で持つ。deferred は件数しか出さないため、自分の PR を deferred の ai_only に入れると
一覧から見えなくなる。

並び順は、ブロックしている PR の本数を第一の軸にする。スタックした PR では親を先に読まないと
子のレビューが無駄になるため、待ち日数より親子関係を優先する。

Slack と Confluence はこのスクリプトでは扱わない。CLI が無く MCP 経由でしか引けないため、
スキル（review-desk の references/queue.md）が担当する。

自分のログインは `gh api user --jq .login` で実行時に解決する。gh にログイン済みであることだけが前提。
GitHub への書き込みはしない（検索と timeline の読み取りのみ）。

出力先は環境変数 REVIEW_QUEUE_DATA_DIR。未設定なら ~/.claude/data/review-desk（無ければ作る）。
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=float(os.environ.get("REVIEW_QUEUE_TZ_OFFSET", "9"))))
DATA_DIR = os.environ.get("REVIEW_QUEUE_DATA_DIR", os.path.expanduser("~/.claude/data/review-desk"))
OUT = os.path.join(DATA_DIR, "queue.json")
STALE_DAYS = int(os.environ.get("REVIEW_QUEUE_STALE_DAYS", "90"))

# approve 済みの PR に、この一覧のアカウントの指摘だけが残っている場合は「返す」に入れない。
# 人間のレビュアーが通したあとに残る AI の指摘は、返信の有無でマージが止まらないため。
AI_REVIEWERS = {
    name.strip()
    for name in os.environ.get(
        "REVIEW_QUEUE_AI_REVIEWERS",
        "claude,coderabbitai,copilot-pull-request-reviewer,github-advanced-security",
    ).split(",")
    if name.strip()
}

PR_FIELDS = """
  number title url createdAt updatedAt isDraft
  baseRefName headRefName additions deletions changedFiles
  author { login __typename }
  repository { nameWithOwner }
  labels(first: 20) { nodes { name } }
  reviewDecision
  reviewRequests(first: 10) { nodes { requestedReviewer { __typename ... on User { login } } } }
  commits(last: 1) { nodes { commit { statusCheckRollup {
    state
    contexts(first: 40) { nodes {
      ... on CheckRun { name conclusion }
      ... on StatusContext { context state }
    } }
  } } } }
"""

THREAD_FIELDS = """
  reviewThreads(first: 50) { nodes {
    isResolved isOutdated path
    comments(last: 1) { nodes { author { login } createdAt } }
  } }
  reviews(first: 30) { nodes { author { login } state submittedAt } }
"""


def gh_graphql(query, **variables):
    cmd = ["gh", "api", "graphql", "-f", f"query={query}"]
    for key, value in variables.items():
        cmd += ["-F", f"{key}={value}"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        raise SystemExit(f"gh api graphql が失敗しました: {result.returncode}")
    return json.loads(result.stdout)


def search_prs(query, extra_fields=""):
    gql = """
    query($q: String!) {
      search(query: $q, type: ISSUE, first: 50) {
        nodes { ... on PullRequest { %s %s } }
      }
    }
    """ % (PR_FIELDS, extra_fields)
    data = gh_graphql(gql, q=query)
    return [n for n in data["data"]["search"]["nodes"] if n]


def my_login():
    result = subprocess.run(["gh", "api", "user", "--jq", ".login"], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit("gh api user が失敗しました。gh auth status を確認してください。")
    return result.stdout.strip()


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def days_since(value, now):
    return (now - parse_time(value)).days


def review_requested_at(repo, number, login, fallback):
    """レビュー依頼が出た時刻を timeline から取る。待ち日数を PR の作成日から数えると、
    作成から何日も経って依頼されたものを過大に見積もるため。取れなければ fallback を返す。"""
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/issues/{number}/timeline",
         "-H", "Accept: application/vnd.github+json", "--paginate",
         "--jq", ".[] | select(.event == \"review_requested\") | "
                 "select(.requested_reviewer.login == \"%s\") | .created_at" % login],
        capture_output=True, text=True,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return fallback, False
    return result.stdout.strip().splitlines()[-1], True


# 承認が揃うまで落ち続けるゲートの検査。コードの失敗ではないため、CI 失敗として数えない。
APPROVAL_GATES = {
    name.strip()
    for name in os.environ.get(
        "REVIEW_QUEUE_APPROVAL_GATES", "All Reviewers Approved (Result),All Reviewers Approved"
    ).split(",")
    if name.strip()
}


def ci_summary(pr):
    commits = pr["commits"]["nodes"]
    if not commits or not commits[0]["commit"]["statusCheckRollup"]:
        return "none", []
    rollup = commits[0]["commit"]["statusCheckRollup"]
    failed, gate_only = [], False
    for ctx in rollup["contexts"]["nodes"]:
        if not ctx:
            continue
        name = ctx.get("name") or ctx.get("context")
        outcome = ctx.get("conclusion") or ctx.get("state")
        if outcome in ("FAILURE", "TIMED_OUT", "ERROR"):
            if name in APPROVAL_GATES:
                gate_only = True
            else:
                failed.append(name)
    state = rollup["state"]
    if state in ("FAILURE", "ERROR") and not failed and gate_only:
        state = "GATE_ONLY"
    return state, failed


# マージしただけでは反映されず、apply が別に要るリポジトリ。
APPLY_REPOS_SUFFIX = os.environ.get("REVIEW_QUEUE_APPLY_REPO_SUFFIX", "")


def build_stacks(prs):
    """同じリポジトリ内で baseRefName が他 PR の headRefName に一致するものを親子とみなし、
    各 PR がブロックしている子孫の本数を返す。"""
    by_head = {}
    for pr in prs:
        by_head[(pr["repository"]["nameWithOwner"], pr["headRefName"])] = pr["number"]

    parent_of = {}
    for pr in prs:
        key = (pr["repository"]["nameWithOwner"], pr["baseRefName"])
        if key in by_head and by_head[key] != pr["number"]:
            parent_of[(pr["repository"]["nameWithOwner"], pr["number"])] = by_head[key]

    blocking = {}
    for pr in prs:
        node = (pr["repository"]["nameWithOwner"], pr["number"])
        count = 0
        for other in prs:
            cursor = (other["repository"]["nameWithOwner"], other["number"])
            seen = set()
            while cursor in parent_of and cursor not in seen:
                seen.add(cursor)
                cursor = (cursor[0], parent_of[cursor])
                if cursor == node:
                    count += 1
                    break
        blocking[node] = count
    return parent_of, blocking


SYSTEMIC_MIN = int(os.environ.get("REVIEW_QUEUE_SYSTEMIC_MIN", "3"))


def reclaim_systemic_failures(author_turn):
    """同じリポジトリで同じ検査が何本も落ちているとき、それを著者の失敗として扱わない。

    典型は、CI の実行環境の更新で言語の版が無くなり、誰の PR でも lint が落ちる形。
    原因は各著者の付け忘れではなく、著者を待っても直らないため、
    まとめて「著者の手番」に落とすとレビューできる PR が一度に消える。

    そこで同じ (リポジトリ, 検査名) で SYSTEMIC_MIN 本以上落ちているものは読むレーンへ戻し、
    環境要因の疑いがあることを理由に書く。原因の断定はしない。"""
    groups = {}
    for item in author_turn:
        for name in item["ci_failed"]:
            groups.setdefault((item["full_repo"], name), []).append(item)

    systemic = {k: v for k, v in groups.items() if len(v) >= SYSTEMIC_MIN}
    if not systemic:
        return []

    reclaimed, seen = [], set()
    for (repo, name), members in systemic.items():
        for item in members:
            key = (item["full_repo"], item["number"])
            if key in seen:
                continue
            seen.add(key)
            author_turn.remove(item)
            labels = []
            if item["blocking"]:
                labels.append(f"{item['blocking']}本をブロック中")
            labels.append(f"{item['waiting_days']}日待ち")
            labels.append(f"{name} が同リポジトリで{len(members)}本失敗。環境要因の疑い・未確認")
            item["reason"] = " / ".join(labels)
            item["systemic_failure"] = name
            reclaimed.append(item)
    return reclaimed


def base_item(pr, now):
    return {
        "repo": pr["repository"]["nameWithOwner"].split("/")[-1],
        "full_repo": pr["repository"]["nameWithOwner"],
        "number": pr["number"],
        "url": pr["url"],
        "title": pr["title"],
        "author": pr["author"]["login"] if pr["author"] else "(unknown)",
        "is_bot": bool(pr["author"]) and pr["author"]["__typename"] == "Bot",
        "draft": pr["isDraft"],
        "additions": pr["additions"],
        "deletions": pr["deletions"],
        "files": pr["changedFiles"],
        "labels": [l["name"] for l in pr["labels"]["nodes"]],
        "updated_days": days_since(pr["updatedAt"], now),
        "created_days": days_since(pr["createdAt"], now),
    }


def collect_read(login, now):
    prs = search_prs(
        "is:open is:pr review-requested:@me archived:false",
        "reviews(last: 30) { nodes { author { login } state submittedAt } }",
    )
    # review-requested:@me はチーム宛ての依頼（bot が Team を指名したもの）まで拾う。
    # 自分個人が指名された PR だけを「読む」レーンに入れ、残りは後回しの team に分ける。
    personal = {
        (p["repository"]["nameWithOwner"], p["number"])
        for p in search_prs("is:open is:pr user-review-requested:@me archived:false")
    }
    parent_of, blocking = build_stacks(prs)
    items, bots, author_turn, stale, drafts, team = [], [], [], [], [], []

    for pr in prs:
        item = base_item(pr, now)
        node = (pr["repository"]["nameWithOwner"], pr["number"])
        if node not in personal:
            item["reason"] = "チーム宛ての依頼（個人の指名なし）"
            item["waiting_days"] = days_since(pr["createdAt"], now)
            team.append(item)
            continue
        ci_state, failed = ci_summary(pr)
        item["ci"] = ci_state
        item["ci_failed"] = failed
        item["blocking"] = blocking.get(node, 0)
        item["parent"] = parent_of.get(node)

        requested_at, exact = review_requested_at(
            pr["repository"]["nameWithOwner"], pr["number"], login, pr["createdAt"]
        )
        item["waiting_days"] = days_since(requested_at, now)
        item["waiting_exact"] = exact

        mine = [
            r for r in pr["reviews"]["nodes"]
            if r["author"] and r["author"]["login"] == login
        ]
        item["rereview"] = bool(mine)
        rereview_label = f"再レビュー依頼（前回 {mine[-1]['state']}）" if mine else None

        if item["is_bot"]:
            item["reason"] = "bot が作った PR"
            bots.append(item)
        elif item["waiting_days"] >= STALE_DAYS:
            item["reason"] = f"{item['waiting_days']}日放置。閉じるか判断する"
            stale.append(item)
        elif item["draft"]:
            item["reason"] = "draft のまま。著者が ready にするのを待つ"
            drafts.append(item)
        elif (failed or ci_state in ("FAILURE", "ERROR")) and not rereview_label:
            detail = "（" + ", ".join(failed) + "）" if failed else ""
            item["reason"] = f"CI 失敗{detail}。著者の手番"
            author_turn.append(item)
        else:
            labels = [rereview_label] if rereview_label else []
            if failed or ci_state in ("FAILURE", "ERROR"):
                labels.append("CI 失敗（" + ", ".join(failed) + "）" if failed else "CI 失敗")
            if item["blocking"]:
                labels.append(f"{item['blocking']}本をブロック中")
            if "顧客影響あり" in item["labels"]:
                labels.append("顧客影響あり")
            labels.append(f"{item['waiting_days']}日待ち")
            if ci_state == "PENDING":
                labels.append("CI 実行中")
            item["reason"] = " / ".join(labels)
            items.append(item)

    items += reclaim_systemic_failures(author_turn)

    in_lane = {(i["full_repo"], i["number"]) for i in items}
    for item in items:
        if item["parent"] and (item["full_repo"], item["parent"]) in in_lane:
            item["reason"] += f" / 先に #{item['parent']}"

    items.sort(key=lambda i: (-i["blocking"], -i["waiting_days"], i["additions"]))
    for group in (author_turn, stale, drafts, bots, team):
        group.sort(key=lambda i: -i["waiting_days"])
    return items, {"bot": bots, "author_turn": author_turn, "stale": stale, "draft": drafts, "team": team}


def collect_mine(login, now):
    prs = search_prs("is:open is:pr author:@me archived:false", THREAD_FIELDS)
    reply, request, stale, ai_only = [], [], [], []
    working, follow, in_review = [], [], []
    parent_of, blocking = build_stacks(prs)

    for pr in prs:
        item = base_item(pr, now)
        node = (pr["repository"]["nameWithOwner"], pr["number"])
        ci_state, failed = ci_summary(pr)
        item["ci"] = ci_state
        item["ci_failed"] = failed
        item["decision"] = pr["reviewDecision"]
        item["parent"] = parent_of.get(node)
        item["blocking"] = blocking.get(node, 0)
        item["base"] = pr["baseRefName"]
        item["needs_apply"] = bool(APPLY_REPOS_SUFFIX) and item["repo"].endswith(APPLY_REPOS_SUFFIX)

        owed = []
        for thread in pr["reviewThreads"]["nodes"]:
            if thread["isResolved"] or not thread["comments"]["nodes"]:
                continue
            last = thread["comments"]["nodes"][0]
            if last["author"] and last["author"]["login"] != login:
                owed.append({
                    "path": thread["path"],
                    "by": last["author"]["login"],
                    "days": days_since(last["createdAt"], now),
                })
        item["owed_threads"] = owed

        reviewers = [
            n["requestedReviewer"]["login"]
            for n in pr["reviewRequests"]["nodes"]
            if n["requestedReviewer"] and n["requestedReviewer"].get("login")
        ]
        item["requested_reviewers"] = reviewers
        reviewed_by_others = any(
            r["author"] and r["author"]["login"] != login for r in pr["reviews"]["nodes"]
        )

        if item["created_days"] >= STALE_DAYS:
            item["reason"] = f"自分の PR が{item['created_days']}日放置。閉じるか進める"
            stale.append(item)
        elif owed:
            oldest = max(t["days"] for t in owed)
            who = ", ".join(sorted({t["by"] for t in owed}))
            if item["decision"] == "APPROVED" and all(t["by"] in AI_REVIEWERS for t in owed):
                item["reason"] = f"approve 済み / 残るのは {who} の指摘{len(owed)}件のみ（返信しなくてもマージは止まらない）"
                follow.append(item)
            else:
                item["reason"] = f"{who} の指摘{len(owed)}件が未返信（最古 {oldest}日）"
                reply.append(item)
        elif pr["reviewDecision"] == "CHANGES_REQUESTED":
            item["reason"] = "変更要求が付いたまま"
            reply.append(item)
        elif item["draft"] and not failed and ci_state in ("SUCCESS", "none", "GATE_ONLY"):
            item["reason"] = "draft だが CI 通過。ready にして依頼できる"
            if ci_state == "GATE_ONLY":
                item["reason"] += "（落ちているのは承認ゲートだけ）"
            request.append(item)
        elif item["draft"]:
            if failed:
                item["reason"] = "draft で CI 失敗（" + ", ".join(failed) + "）"
            elif ci_state in ("FAILURE", "ERROR"):
                item["reason"] = "draft で CI 失敗（検査名は取れず。gh pr checks で要確認）"
            else:
                item["reason"] = "draft で CI 実行中"
            working.append(item)
        elif item["decision"] == "APPROVED":
            labels = ["approve 済み"]
            if failed:
                labels.append("CI 失敗（" + ", ".join(failed) + "）")
            elif ci_state in ("FAILURE", "ERROR"):
                labels.append("CI 失敗（検査名は取れず。要確認）")
            elif ci_state == "PENDING":
                labels.append("CI 実行中")
            if item["needs_apply"]:
                labels.append("マージ後に apply が要る")
            labels.append(f"最終更新 {item['updated_days']}日前")
            item["reason"] = " / ".join(labels)
            follow.append(item)
        elif not reviewers and not reviewed_by_others:
            item["reason"] = "レビュー依頼が出ていない"
            request.append(item)
        else:
            who = ", ".join(reviewers) if reviewers else "レビュアー（依頼は外れている）"
            waited = None
            if reviewers:
                requested_at, exact = review_requested_at(
                    pr["repository"]["nameWithOwner"], pr["number"], reviewers[0], pr["createdAt"]
                )
                if exact:
                    waited = days_since(requested_at, now)
            item["waiting_days"] = waited
            wait_label = f"依頼から {waited}日" if waited is not None else f"最終更新 {item['updated_days']}日前"
            item["reason"] = f"{who} のレビュー待ち / {wait_label}"
            in_review.append(item)

    titles = {(pr["repository"]["nameWithOwner"], pr["number"]): pr["title"] for pr in prs}
    for item in working + follow + in_review + request:
        parent_key = (item["full_repo"], item["parent"])
        if item["parent"] and parent_key in titles:
            item["parent_title"] = titles[parent_key]
            item["reason"] += f" / 先に #{item['parent']}「{titles[parent_key]}」"

    reply.sort(key=lambda i: -max([t["days"] for t in i["owed_threads"]] or [i["updated_days"]]))
    request.sort(key=lambda i: -i["created_days"])
    working.sort(key=lambda i: i["updated_days"])
    follow.sort(key=lambda i: -i["updated_days"])
    in_review.sort(key=lambda i: -(i["waiting_days"] if i["waiting_days"] is not None else i["updated_days"]))
    stale.sort(key=lambda i: -i["created_days"])
    return reply, request, working, follow, stale, ai_only, in_review


def main():
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(__doc__)
        return
    now = datetime.now(timezone.utc)
    login = my_login()
    read, deferred = collect_read(login, now)
    reply, request, working, follow, mine_stale, ai_only, in_review = collect_mine(login, now)
    deferred["stale"] = deferred["stale"] + mine_stale
    deferred["ai_only"] = ai_only

    payload = {
        # GitHub の PR しか集めない。Slack・Confluence の依頼（設計書のレビュー依頼など）は
        # references/queue.md の「2. Slack 分を足す」「3. Confluence 分を足す」を回さないと一覧に出ない。
        "not_collected": "Slack と Confluence は未集計。queue.md の 2・3 を回してから一覧を出す",
        "generated_at": now.astimezone(JST).isoformat(),
        "login": login,
        "stale_days": STALE_DAYS,
        "lanes": {
            "read": read, "reply": reply, "request": request,
            "working": working, "follow": follow, "waiting": in_review,
        },
        "deferred": deferred,
        "counts": {
            "read": len(read),
            "reply": len(reply),
            "request": len(request),
            "working": len(working),
            "follow": len(follow),
            "waiting": len(in_review),
            "deferred": sum(len(v) for v in deferred.values()),
        },
    }

    os.makedirs(DATA_DIR, exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    print("注意: これは GitHub の PR だけの集計です。Slack・Confluence 分（references/queue.md の 2・3）を足してから一覧を出してください。", file=sys.stderr)


if __name__ == "__main__":
    main()
