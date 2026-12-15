let count = 0;

/** Runs `update`, which returns the element that `from` visually turns into.
 * Without View Transitions, or with reduced motion, only the update happens. */
export function morph(from: HTMLElement, update: () => HTMLElement) {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    update();
    return;
  }
  const name = `morph-${++count}`; // two elements with one name cancel the animation
  let to: HTMLElement | undefined;
  from.style.viewTransitionName = name;
  const transition = document.startViewTransition(() => {
    from.style.viewTransitionName = "";
    to = update();
    to.style.viewTransitionName = name;
  });
  transition.ready.catch(() => {}); // a newer transition skips this one: the update still happens
  void transition.finished.finally(() => {
    if (to?.style.viewTransitionName === name) to.style.viewTransitionName = "";
  });
}
