package com.nemotron.chat

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import com.nemotron.chat.ui.ChatScreen
import com.nemotron.chat.ui.NemotronTheme
import com.nemotron.chat.viewmodel.ChatViewModel

class MainActivity : ComponentActivity() {
    private val viewModel: ChatViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            NemotronTheme {
                ChatScreen(viewModel = viewModel)
            }
        }
    }
}
