import { describe, expect, it } from "vitest";
import { filterSongs, formatSongDate } from "./libraryFilter";

const SONGS = [
  { id: "1", title: "Wish You Were Here", artist: "Pink Floyd" },
  { id: "2", title: "Blackbird", artist: "The Beatles" },
  { id: "3", title: "Hallelujah", artist: "Jeff Buckley" },
];

describe("filterSongs", () => {
  it("keeps every song for an empty or blank query, in the same order", () => {
    expect(filterSongs(SONGS, "")).toEqual(SONGS);
    expect(filterSongs(SONGS, "   ")).toEqual(SONGS);
  });

  it("matches the title and the artist, ignoring case", () => {
    expect(filterSongs(SONGS, "wish").map((song) => song.id)).toEqual(["1"]);
    expect(filterSongs(SONGS, "BEATLES").map((song) => song.id)).toEqual(["2"]);
  });

  it("ignores surrounding spaces in the query", () => {
    expect(filterSongs(SONGS, "  buckley ").map((song) => song.id)).toEqual(["3"]);
  });

  it("returns nothing when no song matches", () => {
    expect(filterSongs(SONGS, "zeppelin")).toEqual([]);
  });

  it("does not change the input array", () => {
    const copy = [...SONGS];
    filterSongs(SONGS, "bl");
    expect(SONGS).toEqual(copy);
  });
});

describe("formatSongDate", () => {
  it("formats an ISO timestamp as a local calendar date", () => {
    const local = new Date(2026, 2, 5, 14, 30);
    expect(formatSongDate(local.toISOString())).toBe("2026-03-05");
  });

  it("returns an empty text for a value that is not a date", () => {
    expect(formatSongDate("yesterday")).toBe("");
  });
});
