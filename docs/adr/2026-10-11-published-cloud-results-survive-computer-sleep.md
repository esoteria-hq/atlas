# Published cloud results survive computer sleep

Store a published copy of a finished cloud-computer result independently of the running machine so the rep can download it while EC2 is stopped. Downloading a result must not wake the cloud computer or depend on its mutable task files, avoiding compute costs just to retrieve completed work. Published results survive session deletion and remain until explicitly removed; configurable quotas bound retained storage, and a full store pauses further growth without silently deleting existing results.
