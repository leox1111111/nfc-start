package io.github.leox1111111.nfcstart.shortcuts

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.view.View
import android.widget.RemoteViews
import android.widget.Toast
import io.github.leox1111111.nfcstart.MainActivity
import io.github.leox1111111.nfcstart.R
import io.github.leox1111111.nfcstart.data.Repository
import io.github.leox1111111.nfcstart.model.Setup
import io.github.leox1111111.nfcstart.work.RunSetupWorker
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/** Widżet na ekranie głównym: przyciski pierwszych 4 setupów. */
class SetupsWidget : AppWidgetProvider() {

    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val pending = goAsync()
        CoroutineScope(Dispatchers.IO).launch {
            try {
                val setups = Repository.get(context).currentSetups()
                ids.forEach { manager.updateAppWidget(it, views(context, setups)) }
            } finally {
                pending.finish()
            }
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == ACTION_RUN) {
            val id = intent.getStringExtra(EXTRA_ID) ?: return
            RunSetupWorker.enqueue(context, id, "widget")
            Toast.makeText(context, "NFC Start: ${intent.getStringExtra(EXTRA_NAME) ?: ""}", Toast.LENGTH_SHORT).show()
            return
        }
        super.onReceive(context, intent)
    }

    companion object {
        private const val ACTION_RUN = "io.github.leox1111111.nfcstart.WIDGET_RUN"
        private const val EXTRA_ID = "setup_id"
        private const val EXTRA_NAME = "setup_name"
        private val BUTTONS = intArrayOf(R.id.widget_btn0, R.id.widget_btn1, R.id.widget_btn2, R.id.widget_btn3)

        fun views(context: Context, setups: List<Setup>): RemoteViews {
            val rv = RemoteViews(context.packageName, R.layout.widget_setups)
            val open = PendingIntent.getActivity(
                context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE,
            )
            rv.setOnClickPendingIntent(R.id.widget_title, open)
            rv.setViewVisibility(R.id.widget_empty, if (setups.isEmpty()) View.VISIBLE else View.GONE)
            BUTTONS.forEachIndexed { i, btn ->
                val setup = setups.getOrNull(i)
                if (setup == null) {
                    rv.setViewVisibility(btn, View.GONE)
                } else {
                    rv.setViewVisibility(btn, View.VISIBLE)
                    rv.setTextViewText(btn, "> " + setup.name.uppercase())
                    val intent = Intent(context, SetupsWidget::class.java)
                        .setAction(ACTION_RUN)
                        .putExtra(EXTRA_ID, setup.id)
                        .putExtra(EXTRA_NAME, setup.name)
                    rv.setOnClickPendingIntent(
                        btn,
                        PendingIntent.getBroadcast(context, i, intent,
                            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT),
                    )
                }
            }
            return rv
        }

        /** Odświeża widżety po zmianie setupów. */
        fun refresh(context: Context, setups: List<Setup>) {
            val manager = AppWidgetManager.getInstance(context)
            val ids = manager.getAppWidgetIds(ComponentName(context, SetupsWidget::class.java))
            if (ids.isNotEmpty()) manager.updateAppWidget(ids, views(context, setups))
        }
    }
}
