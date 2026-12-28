"""listkids.py (#227, 301q row 8): tags that stand directly in a list, but are no list item, inner list or caption (PDF/UA-1, veraPDF 7.2-19).

    repair(tags, tree)      gives each such tag a list item of its own, in its place. Returns (what was changed, the lists left as they are)
    items(roles)            the items for loose tags that stand one after another: [(label, body)] by their place, or None when that isn't clear

A label and the body right after it share one item. A body that is no LBody gets one around it. Nothing is retyped or moved, so what is read and
its order stay. A list is left whole, for a person, when a part of it isn't clear: a label without a body after it, text after a labelled body that
may go on with it, or a tag that can't be told from another (stored inside the list, or in two places of the tag tree). A group that holds list items
stays as well, and the rest of its list is still put right. apply.py passes its own ways to read and write the tag tree, so its kept index stays right.
"""
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from typing import Any, NamedTuple

ALLOWED = {'L', 'LI', 'Caption'}
LABELLED = {'LBody', 'P', 'Span', 'Div', 'Quote', 'BlockQuote', 'Note', 'Link', 'Reference', 'Code', 'Figure', 'Formula', 'Table'}   # what a label can stand for
ELSEWHERE = {'TOCI', 'TR', 'TH', 'TD', 'THead', 'TBody', 'TFoot'}      # has a parent type of its own: a list item is no better place
DEEP = 40


class Tree(NamedTuple):
    role: Callable[[Any], str]                                # tag -> its type through the role map
    kids: Callable[[Any], list]
    is_tag: Callable[[Any], bool]
    new_tag: Callable[[str, Any, list], Any]                  # (type, parent, kids) -> a tag
    set_kids: Callable[[Any, list], None]
    set_parent: Callable[[Any, Any], None]                    # (tag, its parent)


class Repair(NamedTuple):
    changed: list[tuple[Any, int]]                            # (list, how many of its tags got an item)
    given: list[Any]                                          # those tags, in reading order
    left: list[Any]                                           # lists with a part that isn't clear


def items(roles: Sequence[str]) -> list[tuple[int | None, int]] | None:
    has_label = 'Lbl' in roles
    if any(role in ELSEWHERE for role in roles) or not has_label and 'LBody' in roles and set(roles) != {'LBody'}:
        return None
    found, at = [], 0
    while at < len(roles):
        if roles[at] == 'Lbl':
            if at + 1 == len(roles) or roles[at + 1] not in LABELLED:
                return None
            found.append((at, at + 1))
            at += 2
            continue
        if has_label and roles[at] != 'LBody':
            return None                                       # it may go on with the body before it
        found.append((None, at))
        at += 1
    return found


def repair(tags: Iterable[tuple[Any, Any]], tree: Tree) -> Repair:
    """tags: every tag with its parent, in reading order; one that is met twice stands in two places."""
    lists, times = {}, Counter()
    for tag, parent in tags:
        times[tag.objgen] += 1
        if tree.role(tag) == 'L':
            lists.setdefault(tag.objgen, tag)
    done = Repair([], [], [])
    for whole in lists.values():
        runs = _loose_runs(whole, tree)
        if not runs:
            continue
        plans = [items([tree.role(tag) for tag in run]) for run in runs]
        clear = all(plan is not None for plan in plans) and _own(whole, times)
        if not clear or not all(_own(tag, times) and _names_parent(tag, whole) for run in runs for tag in run):
            done.left.append(whole)
            continue
        _give_items(whole, runs, plans, tree)
        done.changed.append((whole, sum(map(len, runs))))
        done.given.extend(tag for run in runs for tag in run)
    return done


def _own(tag: Any, times: Counter) -> bool:
    """The tag has a number of its own, (0, 0) is every tag stored inside its parent, and stands in one place."""
    return tag.objgen != (0, 0) and times[tag.objgen] == 1


def _names_parent(tag: Any, parent: Any) -> bool:
    return '/P' in tag and tag['/P'].objgen == parent.objgen


def _loose_runs(whole: Any, tree: Tree) -> list[list[Any]]:
    """The tags of a list that need an item, those right after one another together."""
    runs, goes_on = [], False
    for kid in tree.kids(whole):
        loose = tree.is_tag(kid) and tree.role(kid) not in ALLOWED and not _holds_items(kid, tree)
        if loose and goes_on:
            runs[-1].append(kid)
        elif loose:
            runs.append([kid])
        goes_on = loose
    return runs


def _holds_items(tag: Any, tree: Tree, depth: int = 0) -> bool:
    """List items of the list around the tag: those of a list inside it are its own."""
    for kid in tree.kids(tag) if depth < DEEP else ():
        if not tree.is_tag(kid):
            continue
        role = tree.role(kid)
        if role == 'LI' or role != 'L' and _holds_items(kid, tree, depth + 1):
            return True
    return False


def _give_items(whole: Any, runs: list[list[Any]], plans: list[list[tuple[int | None, int]]], tree: Tree) -> None:
    new_at, taken = {}, set()                                 # {the first tag of an item: the item}, every tag that goes into one
    for run, plan in zip(runs, plans):
        for label, body in plan:
            parts = [run[body]] if label is None else [run[label], run[body]]
            new_at[parts[0].objgen] = _item(whole, parts, tree)
            taken.update(part.objgen for part in parts)
    kids = []
    for kid in tree.kids(whole):
        if not tree.is_tag(kid) or kid.objgen not in taken:
            kids.append(kid)
        elif kid.objgen in new_at:
            kids.append(new_at[kid.objgen])
    tree.set_kids(whole, kids)


def _item(whole: Any, parts: list[Any], tree: Tree) -> Any:
    """parts: a body, with its label before it when it has one."""
    *label, body = parts
    item = tree.new_tag('LI', whole, [])
    if tree.role(body) != 'LBody':
        inside = body
        body = tree.new_tag('LBody', item, [inside])
        tree.set_parent(inside, body)
    for part in (*label, body):
        tree.set_parent(part, item)
    tree.set_kids(item, [*label, body])
    return item
