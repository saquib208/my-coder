import re

path = r"E:\Development\nemotron-chat-android\android-app\app\src\main\java\com\nemotron\chat\ui\ChatScreen.kt"

with open(path, 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Find the MessageBubble function
function_start = -1
function_end = -1

for i, line in enumerate(lines):
    if '@Composable\nprivate fun MessageBubble(msg: ChatMessage) {' in line:
        function_start = i

# Find the end - look for a line that closes the function
# The MessageBubble ends with a closing brace that matches the function
if function_start >= 0:
    # Read lines from function_start onward to find the end
    # The function ends after the last '}' that closes the Row/Column nesting
    for i in range(function_start + 1, min(len(lines), function_start + 100)):
        line = lines[i]
        # Check if this line is just "}" with maybe whitespace, and the next few lines
        # look like they're outside the function
        stripped = line.strip()
        if stripped == '}' and i > function_start + 50:
            # Check if this is likely the end of MessageBubble
            # by looking at what follows
            remaining = lines[i+1:i+5] if i+5 < len(lines) else []
            # If the next lines look like they're at the class level (not nested),
            # this is the end
            next_text = ''.join(remaining).strip()
            if not next_text.startswith(('import', 'package', '@Composable', 'private fun')):
                function_end = i + 1
                break

print(f"Function starts at line {function_start + 1}")
print(f"Function ends at line {function_end + 1 if function_end else 'not found'}")

# New MessageBubble function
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

if function_start >= 0 and function_end > function_start:
    new_lines = lines[:function_start] + [new_function + '\n'] + lines[function_end:]
    
    with open(path, 'w', encoding='utf-8') as f:
        f.writelines(new_lines)
    
    print(f"SUCCESS: Replaced {function_end - function_start} lines with new MessageBubble")
else:
    print("ERROR: Could not find MessageBubble function boundaries")