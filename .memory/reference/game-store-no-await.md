---
classification: internal
project: proj-lessons
doc_type: design
---

# Keep In-Memory Game Updates Fast and Together in One Place

## What happened
At first, we checked whether a chess move matched the current board inside the API route instead of inside `GameStore`. A code review caught two problems. First, if the route paused to `await` something between checking the board and saving the move, two requests arriving at the same time could both slip through and record conflicting moves. Second, `Game.history` was a normal Python list, so other code could edit it directly and bypass our checks.

## What was learned
Our in-memory store stays safe without locks only if checking and updating a game happen together without any pauses (`await`). Keeping the move list editable from outside the store makes it too easy to break game history.

## How to apply this
Keep all `GameStore` methods plain and synchronous—never put `await` inside them. Do the board-position check and the save together inside `GameStore.append_move`. Run any slow async work (like calling Stockfish) in the route handler before calling the store. Expose `Game.history` as a read-only tuple, run `uvicorn` with a single worker, and reset the in-memory store between tests in `backend/tests/conftest.py`.
