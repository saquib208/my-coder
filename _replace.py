#!/usr/bin/env python
import sys

path = r"E:\Development\nemotron-chat-android\android-app\app\src\main\java\com\nemotron\chat\ui\ChatScreen.kt"

with open(path, 'r', encoding='utf-8') as f:
    content = f.read()

# The exact marker we found
start_marker = "@Composable\nprivate fun MessageBubble(msg: ChatMessage) {"
start_idx = content.find(start_marker)

if start_idx < 0:
    print("ERROR: Could not find start marker")
    sys.exit(1)

print(f"Start marker found at index {start_idx}")

# Find the end of the MessageBubble function
# Search for the next @Composable after this one
next_composable_idx = content.find("\n@Composable", start_idx + len(start_marker))

if next_composable_idx < 0:
    # No more composables - replace to end of file
    before = content[:start_idx]
    after = ""
    print("No next @Composable found - replacing to end of file")
else:
    before = content[:start_idx]
    after = content[next_composable_idx:]
    print(f"Found next @Composable at index {next_composable_idx}")

# New MessageBubble function with loading parameter and Shimmer skeleton
new_function = """@Composable
private fun MessageBubble(msg: ChatMessage, loading: Boolean = false) {
    val isUser = msg.role == "user"
    val clipboard = LocalClipboardManager.current
    val context = LocalContext.current

    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start
    ) {
        if (!isUser) {
            Surface(
                shape = CircleShape,
                color = MaterialTheme.colorScheme.primaryContainer,
                modifier = Modifier.size(28.dp)
            ) {
                Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                    Icon(
                        imageVector = Icons.Default.SmartToy,
                        contentDescription = "my-coder",
                        tint = MaterialTheme.colorScheme.onPrimaryContainer,
                        modifier = Modifier.size(16.dp)
                    )
                }
            }
            Spacer(Modifier.width(8.dp))
        }

        Column(
            modifier = Modifier
                .widthIn(max = if (isUser) 300.dp else 620.dp)
                .clip(RoundedCornerShape(18.dp))
                .background(
                    if (isUser) MaterialTheme.colorScheme.primary
                    else Color.Transparent
                )
                .padding(if (isUser) 12.dp else 4.dp)
        ) {
            if (msg.imageUrl != null) {
                AsyncImage(
                    model = msg.imageUrl,
                    contentDescription = if (isUser) "Attached image" else "Generated image",
                    contentScale = ContentScale.Crop,
                    modifier = Modifier
                        .fillMaxWidth()
                        .heightIn(
                            min = if (isUser) 0.dp else 180.dp,
                            max = if (isUser) 220.dp else 360.dp
                        )
                        .clip(RoundedCornerShape(12.dp))
                )
                if (msg.content.isNotBlank()) {
                    Spacer(Modifier.height(8.dp))
                }
            }


            if (msg.content.isNotBlank()) {
                if (isUser) {
                    // User message text with skeleton support
                    if (loading) {
                        Shimmer(
                            modifier = Modifier.fillMaxWidth(),
                            height = 20.dp,
                            horizontalAmount = 10.dp,
                            speed = 1.5f
                        )
                    } else {
                        Text(
                            text = msg.content,
                            color = MaterialTheme.colorScheme.onPrimary,
                            style = MaterialTheme.typography.bodyMedium
                        )
                    }
                } else {
                    AssistantContent(text = msg.content)
                    // Assistant message skeleton
                    Shimmer(
                        modifier = Modifier.fillMaxWidth(),
                        height = 20.dp,
                        horizontalAmount = 10.dp,
                        speed = 1.5f
                    )
                    Spacer(Modifier.height(4.dp))

                    // Copy button
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .align(Alignment.CenterVertically),
                        horizontalArrangement = Arrangement.End,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            text = "Copy",
                            style = MaterialTheme.typography.labelSmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier
                                .clip(RoundedCornerShape(6.dp))
                                .clickable {
                                    clipboard.setText(AnnotatedString(msg.content))
                                    Toast.makeText(context, "Copied to clipboard", Toast.LENGTH_SHORT).show()
                                }
                                .padding(horizontal = 6.dp, vertical = 4.dp)
                        )
                    }
                }
            } else {
                // No content - show skeleton
                if (loading) {
                    Shimmer(
                        modifier = Modifier.fillMaxWidth(),
                        height = 20.dp,
                        horizontalAmount = 10.dp,
                        speed = 1.5f
                    )
                }
            }

            if (!isUser) {
                // Assistant message actions
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .align(Alignment.CenterVertically),
                    horizontalArrangement = Arrangement.End,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "Copy",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .clickable {
                                clipboard.setText(AnnotatedString(msg.content))
                                Toast.makeText(context, "Copied to clipboard", Toast.LENGTH_SHORT).show()
                            }
                            .padding(horizontal = 6.dp, vertical = 4.dp)
                    )

                    // Delete on long-press (coming soon)
                    IconButton(
                        onClick = {
                            // TODO: Implement delete confirmation
                        }
                    ) {
                        Icon(
                            imageVector = Icons.Default.Delete,
                            contentDescription = "Delete message",
                            tint = MaterialTheme.colorScheme.error
                        )
                    }
                }
            }
        }
    }
}"""

# Replace
new_content = before + new_function + after

with open(path, 'w', encoding='utf-8') as f:
    f.write(new_content)

print("SUCCESS: MessageBubble replaced!")