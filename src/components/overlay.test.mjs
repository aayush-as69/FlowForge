import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { createElement as h } from "react";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Modal } from "./overlay.jsx";

afterEach(cleanup);

// A transformed or animated ancestor becomes the containing block for `position: fixed`, which once left the approval
// dialog centred in the page's full height, below the visible screen. The dialog must not live inside its opener's tree.
test("Modal renders on <body>, outside a transformed ancestor", () => {
  const { container } = render(
    h("main", { className: "ff-enter", style: { transform: "translateY(0)" } },
      h(Modal, { open: true, onClose() {}, title: "Review" }, "body text")),
  );
  const dialog = screen.getByRole("dialog");
  assert.ok(document.body.contains(dialog));
  assert.equal(container.contains(dialog), false, "the dialog must not be inside the page content");
  assert.equal(dialog.closest("main"), null);
  assert.equal(screen.getByText("body text").textContent, "body text");
});

test("Modal closes on Escape and the backdrop, and removes itself once closed", async () => {
  let closed = 0;
  const { rerender } = render(h(Modal, { open: true, onClose: () => { closed += 1; }, title: "Review" }, "x"));
  fireEvent.keyDown(document, { key: "Escape" });
  assert.equal(closed, 1);
  fireEvent.click(document.querySelector(".ff-overlay"));
  assert.equal(closed, 2);
  rerender(h(Modal, { open: false, onClose() {}, title: "Review" }, "x"));
  await act(async () => { await new Promise((r) => setTimeout(r, 200)); }); // exit animation window
  assert.equal(screen.queryByRole("dialog"), null);
  assert.equal(document.body.style.overflow, "");
});
