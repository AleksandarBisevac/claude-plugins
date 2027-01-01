- **A session can no longer write a journal row the plugin reads as the owner's decision.**
  One table, `_journal_io.OWNER_EVIDENCE`, names every such row - the high-risk confirmation,
  the standing grants' arm and revoke, the word typed at a drive stop - with its one writer.
  The journal's append refuses each under any other writer or without actor kind `owner`, and
  from inside a writer or reviewer session; `audit-journal.py append` and `merge` refuse them
  outright, where before `append` wrote a `risk.confirmed` row for any session that asked, and
  the drive honoured it as a pre-given confirmation. `record-risk-confirmation.py` refuses to
  run inside a runner-started session and now writes its row as the owner kind, and the drive
  honours a confirmation only when it carries that writer and kind, so one written into the
  file under another writer covers nothing. A confirmation row recorded before this release
  lacks the owner kind and covers nothing either; the drive's high-risk stop now says when one
  exists for the task and names `record-risk-confirmation.py <manifest> --reaffirm`, the
  owner's one command that lists those rows and re-affirms each task one still covers. A merge
  refusing such a row held only by the other branch says to record it again on this branch.
  A lint, `_deps.owner_evidence_drift`, holds every reader of such a row to the table and to
  an `owner_row` call whose answer decides.
  **Residual:** a same-user process outside a runner-started session, or one that strips the
  runner's session marks, can still name the writer itself; a `claude -p` child a model starts
  outside the runner carries no mark, so its prompt hook can arm a grant; and a row written into
  the file by hand is refused by nothing at write time (`SECURITY.md`, *Owner evidence has one
  writer*).
