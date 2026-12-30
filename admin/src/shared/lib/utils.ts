import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

// Joins class names and lets a later Tailwind class win over an earlier one
// (cn("px-2", "px-4") gives "px-4"). Every shadcn component uses it.
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
