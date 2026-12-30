/** An event the page sent as it moved under a hand that didn't. */
export const isStill = ({ movementX, movementY }: { movementX: number; movementY: number }) =>
  movementX === 0 && movementY === 0;
