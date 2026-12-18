# Box task procedures

## Folder, file, search, and comment reads

1. Call `SearchAppActions` with `app="box"` to confirm exact action schemas.
2. Call `get_current_user`, `list_folder_items` (starting at `folder_id="0"` for the root folder), `get_folder`, `get_file`, `search_content`, and `list_file_comments` to gather file IDs and context.

## Approval-gated writes

1. Verify the target numeric parent folder ID or file ID before proposing a write.
2. Before running `create_folder`, `create_comment`, or `create_shared_link`, present the exact target item, folder name or comment text, and link access level through Atlas's action review and wait for explicit user approval.
