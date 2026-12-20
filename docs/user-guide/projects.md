[Index](../USAGE.md) · [Status](../STATUS.md)

> Real model calls are blocked pending verification of provider isolation. Agent workflows below describe the protocol and simulated runs.

# Choosing a folder

*Browse…* beside the repository field (on *Projects → Add project*, behind
*Choose folder…* on Home, and in the first-run wizard) opens the folder dialog
of the system PatchRondo runs on, starting in the folder typed in the field
or the one that holds it:

| System | Dialog |
|---|---|
| Windows | The Explorer dialog with *Select Folder* |
| macOS | The Finder panel of `choose folder`, through `osascript` |
| Linux and other desktops | `kdialog` on KDE, otherwise `zenity`, then the other one; only with `DISPLAY` or `WAYLAND_DISPLAY` set |

The folder chosen fills the field and is checked like a typed path; *Cancel*
leaves the field as it was. While the dialog is open the page says so: if you
do not see it, it may be behind the browser. When the system has no such
dialog (no graphical session, as over SSH; neither `zenity` nor `kdialog`
installed, as in a plain WSL2 Ubuntu), the page says why and lists the
folders itself; so does `PATCHRONDO_NATIVE_PICKER=0`. Under WSL2 the dialog is
the Linux one through WSLg, with Linux paths, because the paths must be the
ones PatchRondo sees.

A folder that is not a Git repository yet, or a repository without commits,
can become one from the same field: *Create a Git repository here…* (or *Make
the first commit…*) lists the files the first commit would hold, with their
sizes; files your `.gitignore` leaves out are not listed. Check the list for
passwords, keys and large files: a commit keeps them in the history. *Create
repository and commit* then runs `git init` and commits exactly those files
as `Initial commit`, with your Git name and email. If Git does not know them,
the page asks for them and uses them for this commit only, without changing
Git's settings. If the folder changed after you looked, the list is shown
again instead. PatchRondo does not do this for a whole drive, your home
folder, its own state folder, or more than 10,000 files or 1 GiB.

# Several projects, and homes created by 0.1

Private state lives in `~/.patchrondo/`; set `PATCHRONDO_HOME` or pass `--home`
to choose another location. A home can hold any number of projects, each with
its own configuration, tasks, worktrees and retrieval index.

A home created by 0.1 keeps working without any migration: its configuration
at the root of the home is listed as a project where it is, marked *0.1 home*,
with all its tasks, logs, handoffs and reports. Another 0.1 home (a different
`--home`) can be added with *Projects → ⋯ → Import a 0.1 state directory*; it
is used in place too. Nothing is moved or rewritten, because Git worktrees
record absolute paths.

---

[Next · Try it with sample data](../getting-started/demo.md)
