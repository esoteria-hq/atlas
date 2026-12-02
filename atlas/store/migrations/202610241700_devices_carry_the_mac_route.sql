-- Whether each Device last said the cloud computer's browsing goes through it (the user's switch
-- on its This Mac sheet), kept while it is away so Atlas can say browsing fell back to the cloud.
ALTER TABLE devices ADD COLUMN mac_route INTEGER NOT NULL DEFAULT 0;
