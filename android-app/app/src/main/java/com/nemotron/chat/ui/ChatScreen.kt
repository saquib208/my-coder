package com.nemotron.chat.ui

import android.net.Uri
import android.widget.Toast
import android.content.Intent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Brush
import androidx.compose.material.icons.filled.Chat
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Code
import androidx.compose.material.icons.filled.Image
import androidx.compose.material.icons.filled.Menu
import androidx.compose.material.icons.filled.Send
import androidx.compose.material.icons.filled.SmartToy
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalDrawerSheet
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.collectAsState
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import com.nemotron.chat.R
import com.nemotron.chat.model.ChatMessage
import com.nemotron.chat.model.Conversation
import com.nemotron.chat.viewmodel.ChatViewModel
import kotlinx.coroutines.launch

@Composable
fun ChatScreen(viewModel: ChatViewModel) {
    val messages by viewModel.messages.collectAsState()
    val conversations by viewModel.conversations.collectAsState()
    val activeConversationId by viewModel.activeConversationId.collectAsState()
    val isSending by viewModel.isSending.collectAsState()
    val isGeneratingImage by viewModel.isGeneratingImage.collectAsState()
    val error by viewModel.error.collectAsState()

    var inputText by remember { mutableStateOf("") }
    var selectedImage by remember { mutableStateOf<Uri?>(null) }
    var imageMode by remember { mutableStateOf(false) }

    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val listState = rememberLazyListState()
    val drawerState = rememberDrawerState(initialValue = DrawerValue.Closed)

    val imagePicker = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.GetContent()
    ) { uri ->
        if (uri != null) selectedImage = uri
    }

    LaunchedEffect(error) {
        val msg = error
        if (msg != null) {
            // Show a persistent Snackbar-like Toast with a retry action
            Toast.makeText(context, msg, Toast.LENGTH_LONG).show()
            viewModel.clearError()
        }
    }

    // reverseLayout: item 0 is at the bottom, so scrolling to 0 follows new tokens.
    LaunchedEffect(
        messages.size,
        messages.lastOrNull()?.content?.length,
        messages.lastOrNull()?.reasoning?.length,
        messages.lastOrNull()?.imageUrl?.length,
        isSending
    ) {
        if (messages.isNotEmpty() || isSending) {
            listState.scrollToItem(0)
        }
    }

    BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
        val wide = maxWidth >= 720.dp

        ModalNavigationDrawer(
            drawerState = drawerState,
            gesturesEnabled = !wide,
            drawerContent = {
                ModalDrawerSheet(modifier = Modifier.width(300.dp)) {
                    Sidebar(
                        conversations = conversations,
                        activeId = activeConversationId,
                        showBrandHeader = true,
                        onNewChat = {
                            viewModel.newConversation()
                            scope.launch { drawerState.close() }
                        },
                        onSelect = { id ->
                            viewModel.selectConversation(id)
                            scope.launch { drawerState.close() }
                        },
                        onDelete = { id -> viewModel.deleteConversation(id) }
                    )
                }
            }
        ) {
            Row(modifier = Modifier.fillMaxSize()) {
                if (wide) {
                    Sidebar(
                        conversations = conversations,
                        activeId = activeConversationId,
                        showBrandHeader = false,
                        onNewChat = { viewModel.newConversation() },
                        onSelect = { id -> viewModel.selectConversation(id) },
                        onDelete = { id -> viewModel.deleteConversation(id) }
                    )
                    Box(
                        modifier = Modifier
                            .width(1.dp)
                            .fillMaxHeight()
                            .background(MaterialTheme.colorScheme.outlineVariant)
                    )
                }

                Column(
                    modifier = Modifier
                        .weight(1f)
                        .fillMaxHeight()
                ) {
                    TopHeader(
                        showMenu = !wide,
                        onMenuClick = { scope.launch { drawerState.open() } },
                        onClearChat = { viewModel.clearChat() }
                    )

                    LazyColumn(
                        state = listState,
                        reverseLayout = true,
                        modifier = Modifier
                            .weight(1f)
                            .fillMaxWidth(),
                        contentPadding = PaddingValues(12.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        if (isSending) {
                            item(key = "typing") {
                                TypingIndicator(isGeneratingImage = isGeneratingImage)
                            }
                        }

                        if (messages.isEmpty() && !isSending) {
                            item(key = "empty") {
                                EmptyState(
                                    modifier = Modifier.fillParentMaxHeight(0.9f),
                                    onSuggestion = { prompt, isImage ->
                                        if (isImage) {
                                            viewModel.generateImage(prompt)
                                        } else {
                                            viewModel.sendMessage(prompt, null)
                                        }
                                    }
                                )
                            }
                        }

                        items(
                            items = messages.asReversed(),
                            key = { it.id }
                        ) { message ->
                            val isLastAssistant = message.role == "assistant" && message.id == messages.lastOrNull { it.role == "assistant" }?.id
                            MessageBubble(
                                msg = message,
                                onDelete = { viewModel.deleteMessage(message.id) },
                                onRegenerate = { viewModel.regenerateLastResponse() },
                                onClearChat = { viewModel.clearChat() },
                                isLastAssistant = isLastAssistant
                            )
                        }
                    }

                    InputBar(
                        text = inputText,
                        onTextChange = { inputText = it },
                        selectedImage = selectedImage,
                        imageMode = imageMode,
                        onToggleImageMode = { imageMode = !imageMode },
                        isSending = isSending,
                        onStop = { viewModel.stopGeneration() },
                        onPickImage = { imagePicker.launch("image/*") },
                        onRemoveImage = { selectedImage = null },
                        onSend = {
                            val textToSend = inputText
                            val imageToSend = selectedImage?.toString()
                            val makeImage = imageMode && imageToSend == null
                            inputText = ""
                            selectedImage = null
                            imageMode = false
                            if (makeImage) {
                                viewModel.generateImage(textToSend)
                            } else {
                                viewModel.sendMessage(textToSend, imageToSend)
                            }
                        },
                        enabled = !isSending && (inputText.isNotBlank() || selectedImage != null)
                    )
                }
            }
        }
    }
}

@Composable
private fun TopHeader(showMenu: Boolean, onMenuClick: () -> Unit, onClearChat: () -> Unit = {}) {
    Surface(color = MaterialTheme.colorScheme.surface, tonalElevation = 2.dp) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 8.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            if (showMenu) {
                IconButton(onClick = onMenuClick) {
                    Icon(
                        imageVector = Icons.Default.Menu,
                        contentDescription = "Chat history"
                    )
                }
            } else {
                Spacer(Modifier.width(8.dp))
            }
            androidx.compose.foundation.Image(
                painter = painterResource(id = R.drawable.app_icon_side),
                contentDescription = null,
                modifier = Modifier.size(28.dp).clip(CircleShape)
            )
            Spacer(Modifier.width(10.dp))
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = "AI Assistant",
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold
                )
                Text(
                    text = "Your AI coding assistant",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            Text(
                text = "Clear",
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.primary,
                modifier = Modifier
                    .clip(RoundedCornerShape(8.dp))
                    .clickable { onClearChat() }
                    .padding(horizontal = 10.dp, vertical = 8.dp)
            )
        }
    }
}

@Composable
private fun Sidebar(
    conversations: List<Conversation>,
    activeId: String,
    showBrandHeader: Boolean,
    onNewChat: () -> Unit,
    onSelect: (String) -> Unit,
    onDelete: (String) -> Unit = {}
) {
    Column(
        modifier = Modifier
            .width(280.dp)
            .fillMaxHeight()
            .background(MaterialTheme.colorScheme.surface)
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        if (showBrandHeader) {
            Text(
                text = "AI Assistant",
                style = MaterialTheme.typography.titleLarge,
                fontWeight = FontWeight.Bold
            )
        }
        OutlinedButton(onClick = onNewChat, modifier = Modifier.fillMaxWidth()) {
            Icon(Icons.Default.Chat, contentDescription = null)
            Spacer(Modifier.width(8.dp))
            Text("New chat")
        }
        HorizontalDivider()
        Text(
            text = "Chats",
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        LazyColumn(
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            items(
                items = conversations,
                key = { it.id }
            ) { conv ->
                val selected = conv.id == activeId
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(
                            if (selected) MaterialTheme.colorScheme.secondaryContainer
                            else Color.Transparent
                        )
                        .clickable { onSelect(conv.id) }
                        .padding(horizontal = 10.dp, vertical = 10.dp)
                ) {
                    Icon(
                        imageVector = Icons.Default.Chat,
                        contentDescription = null,
                        tint = if (selected) MaterialTheme.colorScheme.onSecondaryContainer
                        else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(16.dp)
                    )
                    Spacer(Modifier.width(8.dp))
                    Text(
                        text = conv.title,
                        style = MaterialTheme.typography.bodyMedium,
                        color = if (selected) MaterialTheme.colorScheme.onSecondaryContainer
                        else MaterialTheme.colorScheme.onSurface,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.weight(1f)
                    )
                    Text(
                        text = "✕",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .clickable { onDelete(conv.id) }
                            .padding(horizontal = 6.dp, vertical = 4.dp)
                    )
                }
            }
        }
        Text(
            text = "Chats are saved on this device",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Composable
private fun EmptyState(modifier: Modifier = Modifier, onSuggestion: (String, Boolean) -> Unit) {
    Column(
        modifier = modifier
            .fillMaxWidth()
            .padding(horizontal = 20.dp, vertical = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center
    ) {
        Surface(
            shape = CircleShape,
            color = MaterialTheme.colorScheme.primaryContainer,
            modifier = Modifier.size(56.dp)
        ) {
            Box(modifier = Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
                androidx.compose.foundation.Image(
                    painter = painterResource(id = R.drawable.app_icon_side),
                    contentDescription = null,
                    modifier = Modifier.size(40.dp).clip(CircleShape)
                )
            }
        }
        Spacer(Modifier.height(12.dp))
        Text(
            text = "What can I help you build?",
            style = MaterialTheme.typography.titleLarge,
            fontWeight = FontWeight.SemiBold,
            textAlign = TextAlign.Center
        )
        Spacer(Modifier.height(4.dp))
        Text(
            text = "Chat, generate images, and paste code or screenshots.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center
        )
        Spacer(Modifier.height(18.dp))
        Column(
            modifier = Modifier.widthIn(max = 520.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            SuggestionCard(
                icon = Icons.Default.Code,
                title = "Build a REST API",
                subtitle = "FastAPI + Pydantic, CRUD endpoints",
                onClick = {
                    onSuggestion(
                        "Build a REST API in FastAPI with CRUD endpoints and Pydantic models. Explain the code.",
                        false
                    )
                }
            )
            SuggestionCard(
                icon = Icons.Default.Code,
                title = "Kotlin help",
                subtitle = "Write a coroutine-based API client with error handling",
                onClick = {
                    onSuggestion(
                        "Show me a clean Kotlin coroutine-based API client with error handling.",
                        false
                    )
                }
            )
            SuggestionCard(
                icon = Icons.Default.Brush,
                title = "Create an image",
                subtitle = "A futuristic robot coding on a laptop, digital art",
                onClick = {
                    onSuggestion("A futuristic robot coding on a laptop, digital art", true)
                }
            )
        }
    }
}

@Composable
private fun SuggestionCard(
    icon: ImageVector,
    title: String,
    subtitle: String,
    onClick: () -> Unit
) {
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(14.dp),
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .clickable(onClick = onClick)
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Icon(
                imageVector = icon,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
                modifier = Modifier.size(20.dp)
            )
            Spacer(Modifier.width(10.dp))
            Column {
                Text(
                    text = title,
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.Medium
                )
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis
                )
            }
        }
    }
}

@Composable
@Composable
private fun MessageBubble(
    msg: ChatMessage,
    onDelete: () -> Unit = {},
    onRegenerate: () -> Unit = {},
    onClearChat: () -> Unit = {},
    isLastAssistant: Boolean = false
) {
    val isUser = msg.role == "user"
    val clipboard = LocalClipboardManager.current
    val context = LocalContext.current

    fun shareText(text: String) {
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, text)
        }
        context.startActivity(Intent.createChooser(intent, "Share message"))
    }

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
                        contentDescription = "AI Assistant",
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
                if (msg.content.isNotBlank()) Spacer(Modifier.height(8.dp))
            }

            if (msg.content.isNotBlank()) {
                if (isUser) {
                    Text(
                        text = msg.content,
                        color = MaterialTheme.colorScheme.onPrimary,
                        style = MaterialTheme.typography.bodyMedium
                    )
                } else {
                    AssistantContent(text = msg.content)
                }
            }

            Spacer(Modifier.height(6.dp))
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.End,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "Copy",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (isUser) MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.85f) else MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .clickable {
                            clipboard.setText(AnnotatedString(msg.content))
                            Toast.makeText(context, "Copied", Toast.LENGTH_SHORT).show()
                        }
                        .padding(horizontal = 6.dp, vertical = 4.dp)
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    text = "Share",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (isUser) MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.85f) else MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .clickable { shareText(msg.content) }
                        .padding(horizontal = 6.dp, vertical = 4.dp)
                )
                if (isLastAssistant) {
                    Spacer(Modifier.width(8.dp))
                    Text(
                        text = "Redo",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier
                            .clip(RoundedCornerShape(6.dp))
                            .clickable { onRegenerate() }
                            .padding(horizontal = 6.dp, vertical = 4.dp)
                    )
                }
                Spacer(Modifier.width(8.dp))
                Text(
                    text = "Delete",
                    style = MaterialTheme.typography.labelSmall,
                    color = if (isUser) MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.85f) else MaterialTheme.colorScheme.error,
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .clickable { onDelete() }
                        .padding(horizontal = 6.dp, vertical = 4.dp)
                )
            }
        }
    }
}

private sealed class ContentSegment {
    data class Text(val text: String) : ContentSegment()
    data class Code(val language: String, val code: String) : ContentSegment()
}

private fun splitCodeBlocks(text: String): List<ContentSegment> {
    val segments = mutableListOf<ContentSegment>()
    var index = 0
    while (index < text.length) {
        val fenceStart = text.indexOf("```", index)
        if (fenceStart < 0) {
            val rest = text.substring(index)
            if (rest.isNotBlank()) segments += ContentSegment.Text(rest.trim())
            break
        }
        val before = text.substring(index, fenceStart)
        if (before.isNotBlank()) segments += ContentSegment.Text(before.trim())
        val firstNl = text.indexOf('\n', fenceStart + 3)
        if (firstNl < 0) {
            val rest = text.substring(fenceStart)
            if (rest.isNotBlank()) segments += ContentSegment.Text(rest.trim())
            break
        }
        val language = text.substring(fenceStart + 3, firstNl).trim()
        val fenceEnd = text.indexOf("```", firstNl + 1)
        if (fenceEnd < 0) {
            segments += ContentSegment.Code(language, text.substring(firstNl + 1).trimEnd())
            break
        }
        segments += ContentSegment.Code(language, text.substring(firstNl + 1, fenceEnd).trimEnd())
        index = fenceEnd + 3
    }
    if (segments.isEmpty()) segments += ContentSegment.Text(text)
    return segments
}

private fun cleanMarkdown(input: String): String {
    return input.lines().joinToString("\n") { line ->
        var l = line
            .replace(Regex("^#{1,6}\\s+"), "")
            .replace("**", "")
            .replace("__", "")
            .replace("`", "")
            .replace(Regex("^>\\s?"), "")
        if (l.matches(Regex("^[-*]\\s+.*"))) l = "• " + l.replace(Regex("^[-*]\\s+"), "")
        if (l.matches(Regex("^\\d+\\.\\s+.*"))) l = l.replace(Regex("^\\d+\\.\\s+"), "")
        l
    }.trim()
}

@Composable
private fun AssistantContent(text: String) {
    val segments = remember(text) { splitCodeBlocks(text) }
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SelectionContainer {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                segments.forEach { segment ->
                    when (segment) {
                        is ContentSegment.Text -> Text(
                            text = cleanMarkdown(segment.text),
                            color = MaterialTheme.colorScheme.onSurface,
                            style = MaterialTheme.typography.bodyMedium
                        )
                        is ContentSegment.Code -> CodeBlock(
                            language = segment.language,
                            code = segment.code
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun CodeBlock(language: String, code: String) {
    val clipboard = LocalClipboardManager.current
    val context = LocalContext.current
    Surface(
        color = MaterialTheme.colorScheme.surfaceVariant,
        shape = RoundedCornerShape(10.dp),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(10.dp)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(
                    text = language.ifBlank { "code" }.uppercase(),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f)
                )
                Text(
                    text = "Copy",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier
                        .clip(RoundedCornerShape(6.dp))
                        .clickable {
                            clipboard.setText(AnnotatedString(code))
                            Toast.makeText(context, "Code copied", Toast.LENGTH_SHORT).show()
                        }
                        .padding(horizontal = 8.dp, vertical = 4.dp)
                )
            }
            Spacer(Modifier.height(6.dp))
            Text(
                text = code,
                fontFamily = FontFamily.Monospace,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurface,
                softWrap = false,
                modifier = Modifier.horizontalScroll(rememberScrollState())
            )
        }
    }
}

@Composable
private fun TypingIndicator(isGeneratingImage: Boolean) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.Start,
        verticalAlignment = Alignment.CenterVertically
    ) {
        CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
        Spacer(Modifier.width(8.dp))
        Text(
            text = if (isGeneratingImage) "Creating your image… (~5–20s)" else "AI Assistant is thinking…",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Composable
private fun InputBar(
    text: String,
    onTextChange: (String) -> Unit,
    selectedImage: Uri?,
    imageMode: Boolean,
    onToggleImageMode: () -> Unit,
    isSending: Boolean,
    onStop: () -> Unit,
    onPickImage: () -> Unit,
    onRemoveImage: () -> Unit,
    onSend: () -> Unit,
    enabled: Boolean
) {
    Surface(color = MaterialTheme.colorScheme.surface, tonalElevation = 2.dp) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(10.dp)
        ) {
            if (imageMode) {
                Text(
                    text = "Image mode: describe the image you want, then tap ✨",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.padding(start = 8.dp, bottom = 6.dp)
                )
            }

            if (selectedImage != null) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.padding(start = 8.dp, bottom = 6.dp)
                ) {
                    AsyncImage(
                        model = selectedImage,
                        contentDescription = "Selected image",
                        contentScale = ContentScale.Crop,
                        modifier = Modifier
                            .size(64.dp)
                            .clip(RoundedCornerShape(10.dp))
                    )
                    IconButton(onClick = onRemoveImage) {
                        Icon(Icons.Default.Close, contentDescription = "Remove image")
                    }
                }
            }

            Row(verticalAlignment = Alignment.Bottom) {
                IconButton(onClick = onToggleImageMode, enabled = !isSending) {
                    Icon(
                        imageVector = Icons.Default.Brush,
                        contentDescription = if (imageMode) "Image mode on" else "Create an image",
                        tint = if (imageMode) MaterialTheme.colorScheme.primary
                        else MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }

                IconButton(onClick = onPickImage, enabled = !isSending) {
                    Icon(Icons.Default.Image, contentDescription = "Attach image")
                }

                OutlinedTextField(
                    value = text,
                    onValueChange = onTextChange,
                    modifier = Modifier.weight(1f),
                    placeholder = {
                        Text(
                            if (imageMode) "Describe the image to create…"
                            else "Message my-coder…"
                        )
                    },
                    maxLines = 5,
                    shape = RoundedCornerShape(24.dp),
                    enabled = !isSending
                )

                Spacer(Modifier.width(6.dp))

                if (isSending) {
                    FilledIconButton(onClick = onStop) {
                        Icon(
                            imageVector = Icons.Default.Stop,
                            contentDescription = "Stop generating"
                        )
                    }
                } else {
                    FilledIconButton(onClick = onSend, enabled = enabled) {
                        Icon(
                            imageVector = if (imageMode && selectedImage == null) Icons.Default.AutoAwesome
                            else Icons.Default.Send,
                            contentDescription = if (imageMode) "Generate image" else "Send"
                        )
                    }
                }
            }
        }
    }
}
