// The focus goes to a thing the user asked for, without the page moving under it.
export const goTo = (to: HTMLElement | null | undefined): void => {
  to?.focus({ preventScroll: true });
};
