"""
pcbx.project - one KiCad project as pcbx sees it: the files that belong together and what is read from them.

    project = Project.open("x.kicad_pro")      # or the .kicad_pcb, the root .kicad_sch, or the folder
    project.board()                             # pcbx.board.Board (read once)
    project.rules()                             # pcbx.designrules.Rules: what KiCad's DRC will enforce
    project.pro / project.dru                   # ProjectFile / DruFile or None
    copy = project.copy_to(run_folder)          # the whole project as a working COPY (HR-OUT-01)

A board without a .kicad_pro (generated fixtures) is a project too: rules then fall back to KiCad's defaults,
which `rules().describe()` shows.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

from . import holdout, kicad
from .board import Board
from .designrules import Rules
from .kfile import DruFile, ProjectFile


class ProjectError(ValueError):
    pass


class Project:
    def __init__(self, folder: Path, stem: str):
        self.dir = Path(folder)
        self.name = stem
        self.pcb_path = self.dir / f"{stem}.kicad_pcb"
        self.pro_path = self.dir / f"{stem}.kicad_pro"
        self.sch_path = self.dir / f"{stem}.kicad_sch"
        self.dru_path = self.dir / f"{stem}.kicad_dru"
        if not self.pcb_path.is_file():
            raise ProjectError(f"no board file {self.pcb_path}")
        holdout.guard(self.pcb_path)
        self.pro: Optional[ProjectFile] = ProjectFile.load(self.pro_path) if self.pro_path.is_file() else None
        self.dru: Optional[DruFile] = DruFile.load(self.dru_path) if self.dru_path.is_file() else None
        self._board: Optional[Board] = None
        self._rules: Optional[Rules] = None

    @classmethod
    def open(cls, path) -> "Project":
        path = Path(path)
        if path.is_dir():
            projects = sorted(path.glob("*.kicad_pro")) or sorted(path.glob("*.kicad_pcb"))
            if len(projects) != 1:
                raise ProjectError(f"{path} holds {len(projects)} projects: name the .kicad_pro file")
            path = projects[0]
        if path.suffix.lower() not in (".kicad_pro", ".kicad_pcb", ".kicad_sch"):
            raise ProjectError(f"not a KiCad project, board or schematic: {path.name}")
        return cls(path.parent, path.stem)

    @property
    def has_schematic(self) -> bool:
        return self.sch_path.is_file()

    def board(self, reload: bool = False) -> Board:
        if self._board is None or reload:
            self._board = Board.load(self.pcb_path)
        return self._board

    def rules(self) -> Rules:
        if self._rules is None:
            self._rules = Rules(self._board, self.pro, self.dru)
        return self._rules

    def copy_to(self, folder, stem: Optional[str] = None) -> "Project":
        """Copy board, project file, rules file, schematic sheets and local libraries to `folder`.
        This is how every pcbx command starts: all further writing happens in the copy."""
        folder = Path(folder)
        if folder.resolve() == self.dir.resolve():
            raise ProjectError("the working copy must be in another folder than the project (HR-OUT-01)")
        stem = stem or self.name
        kicad.copy_project_context(self.dir, folder, self.name, stem)
        shutil.copyfile(self.pcb_path, folder / f"{stem}.kicad_pcb")
        return Project(folder, stem)

    def __repr__(self) -> str:
        return f"Project({self.name!r}, {self.dir})"
