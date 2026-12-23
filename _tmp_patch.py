import re

path = r"E:\Development\nemotron-chat-android\android-app\app\src\main\java\com\nemotron\chat\ui\ChatScreen.kt"

with open(path, 'r', encoding='utf-8') as f:
    content = f.read()

# old string - the section we want to replace
old = """if (msg.content.isNotBlank()) {
                if (isUser) {
                    Text(
                        text = msg.content,
                        color = MaterialTheme.colorScheme.onPrimary,
                        style = MaterialTheme.typography.bodyMedium
                    )
                } else {
                    AssistantContent(text = msg.content)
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
                    }
                }
            }"""

# new string - with Shimmer skeleton
new = """if (msg.content.isNotBlank()) {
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
                    }
                }
            }"""

if old in content:
    content = content.replace(old, new)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(content)
    print("SUCCESS: File updated")
else:
    print("OLD STRING NOT FOUND")
    # Show what's actually there around line 555
    lines = content.split('\n')
    for i, line in enumerate(lines[554:570], start=555):
        print(f"{i}: {repr(line)}")