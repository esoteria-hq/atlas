// How far along a sideways page the user has gone, in pixels: Atlas's orb rolls as they go
// (components/orb/orb-hand.ts). One page is on screen at a time, so one number.
import { atom } from "nanostores";

export const $walked = atom(0);
