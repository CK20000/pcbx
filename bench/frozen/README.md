# bench/frozen - the judge's own copy of the pcbx foundation

`pcbx_snapshot/` is a copy of `pcbx/{__init__,sexpr,geom,kfile,board,kicad,holdout}.py` taken when the benchmark was
frozen. `bench/score.py` imports only this copy, so later changes of the engine cannot change the judge.
Hashes: `bench/FROZEN.json`. Nobody edits these files.
