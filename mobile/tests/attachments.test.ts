import { test } from "node:test";
import assert from "node:assert/strict";
import { photoFile, remainingPhotos } from "../src/chat/attachments";
import { MESSAGE_FILES } from "../../desktop/src/contract/generated";

test("the selected picture is named for the delivered bytes, including camera conversions", () => {
  const camera = {
    uri: "file:///camera/9A.jpeg",
    mimeType: "image/jpeg",
    fileSize: 451,
    fileName: "IMG_9999.HEIC",
    width: 44,
    height: 64,
  };
  assert.equal(photoFile(camera, 1).name, "IMG_9999.jpg");
  assert.equal(photoFile({ ...camera, fileName: null }, 3).name, "Photo 3.jpg");
  const png = photoFile(
    { ...camera, fileName: "Logo.png", mimeType: "image/png" },
    1,
  );
  assert.equal(png.name, "Logo.png");
  assert.equal(png.size, 451);
  assert.equal(png.mimeType, "image/png");
  assert.equal(
    photoFile({ ...camera, fileName: "../private/file.jpg" }, 1).name,
    "file.jpg",
  );
  assert.equal(
    photoFile(
      {
        ...camera,
        fileName: "photo.png",
        mimeType: undefined,
        uri: "blob://sample",
      },
      1,
    ).mimeType,
    "image/png",
  );
});
test("a full composer cannot reopen Photos with a zero (unlimited) selection limit", () => {
  assert.equal(remainingPhotos(1), MESSAGE_FILES.perMessage - 1);
  assert.throws(() => remainingPhotos(MESSAGE_FILES.perMessage), /Remove/);
});
