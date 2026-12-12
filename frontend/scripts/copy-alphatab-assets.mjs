// Copies alphaTab's music font (Bravura) from the installed package into public/font, so Vite serves
// it from the same origin (ADR-0005: no CDN). Runs before dev and build. The copy is git-ignored.
import { cpSync, mkdirSync } from "node:fs";

mkdirSync("public/font", { recursive: true });
cpSync("node_modules/@coderline/alphatab/dist/font", "public/font", { recursive: true });
