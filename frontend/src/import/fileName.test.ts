import { describe, expect, it } from "vitest";
import { suggestTitleAndArtist } from "./fileName";

describe("suggestTitleAndArtist", () => {
  it("removes the directory and the extension and turns underscores into spaces", () => {
    expect(suggestTitleAndArtist("C:\\Music\\my_first_song.mp3")).toEqual({ title: "my first song", artist: "" });
  });

  it("handles forward slashes as well as backslashes", () => {
    expect(suggestTitleAndArtist("/home/user/songs/some_track.wav")).toEqual({ title: "some track", artist: "" });
  });

  it("splits 'Artist - Title' into the two fields", () => {
    expect(suggestTitleAndArtist("C:\\Music\\Radiohead - Creep.flac")).toEqual({
      title: "Creep",
      artist: "Radiohead",
    });
  });

  it("collapses repeated spaces and trims the result", () => {
    expect(suggestTitleAndArtist("  a__b  .mp3")).toEqual({ title: "a b", artist: "" });
  });

  it("keeps a name without an extension", () => {
    expect(suggestTitleAndArtist("C:\\x\\plain")).toEqual({ title: "plain", artist: "" });
  });
});
