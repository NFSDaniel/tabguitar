// Copies the Bravura music font from the alphaTab package into public/font (git-ignored).
import { cpSync, mkdirSync } from "node:fs";
mkdirSync("public/font", { recursive: true });
cpSync("node_modules/@coderline/alphatab/dist/font", "public/font", { recursive: true });
