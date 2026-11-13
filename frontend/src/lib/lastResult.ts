// Hands the check-in that just came back from the server to the result screen without re-fetching it.
import type { Checkin } from "./api";

let last: Checkin | null = null;

export const setLastResult = (c: Checkin) => {
  last = c;
};

export const getLastResult = () => last;
