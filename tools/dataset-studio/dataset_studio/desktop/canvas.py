"""Transient pointer gestures. Only a completed change goes to the worker."""

HANDLE = 4


def corners(box):
    left, top, right, bottom = box
    return ((left, top), (right, top), (left, bottom), (right, bottom))


class Canvas:
    def __init__(self, view, boxes, selected=None):
        self.view = view
        self.boxes = boxes
        self.selected = selected if selected in boxes else None
        self.drawing = False
        self.anchor = self.handle = self.draft = None

    @property
    def box(self):
        return self.boxes.get(self.selected)

    def cycle(self):
        keys = list(self.boxes)
        if keys:
            self.selected = keys[(keys.index(self.selected) + 1) % len(keys)] if self.selected else keys[0]
        self.drawing = False

    def screen(self, box):
        left, top = self.view.display(*box[:2])
        right, bottom = self.view.display(*box[2:])
        return left, top, max(left + 1, right), max(top + 1, bottom)

    def overlays(self):
        for key, box in self.boxes.items():
            if key != self.selected:
                yield self.screen(box), False
        if self.draft or self.box:
            yield self.screen(self.draft or self.box), True

    def begin(self, x, y):
        if self.box and not self.drawing:
            handles = corners(self.screen(self.box))
            distances = [max(abs(x - cx), abs(y - cy)) for cx, cy in handles]
            if min(distances) <= HANDLE:
                self.handle = distances.index(min(distances))
                self.anchor = self.view.boundary(x, y)
                return True
        px, py = self.view.original(x, y)
        if not (0 <= px <= self.view.width and 0 <= py <= self.view.height):
            return False
        if self.drawing or not self.box or not contains(self.box, px, py):
            self.selected = None
            if not self.drawing:
                self.selected = next((key for key in reversed(self.boxes)
                                      if contains(self.boxes[key], px, py)), None)
        self.anchor = self.view.boundary(x, y)
        return True

    def drag(self, x, y):
        ax, ay = self.anchor
        x, y = self.view.boundary(x, y)
        w, h = self.view.width, self.view.height
        if not self.box:
            self.draft = None if x == ax or y == ay else (min(x, ax), min(y, ay), max(x, ax), max(y, ay))
            return
        left, top, right, bottom = self.box
        dx, dy = x - ax, y - ay
        if self.handle is None:
            dx = max(-left, min(w - right, dx))
            dy = max(-top, min(h - bottom, dy))
            self.draft = left + dx, top + dy, right + dx, bottom + dy
        else:
            if self.handle in (0, 2):
                left = max(0, min(right - 1, left + dx))
            else:
                right = min(w, max(left + 1, right + dx))
            if self.handle in (0, 1):
                top = max(0, min(bottom - 1, top + dy))
            else:
                bottom = min(h, max(top + 1, bottom + dy))
            self.draft = left, top, right, bottom

    def cancel(self):
        self.anchor = self.handle = self.draft = None
        self.drawing = False

    def finish(self, x, y):
        self.drag(x, y)
        box = self.draft
        self.cancel()
        if box and box != self.box:
            return self.selected, box


def contains(box, x, y):
    left, top, right, bottom = box
    return left <= x < right and top <= y < bottom
