package fr.squabot.app

import android.content.Context
import androidx.glance.appwidget.updateAll
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import java.util.concurrent.TimeUnit

/** Toutes les 30 minutes : nouvel état, puis mise à jour des widgets. */
class Rafraichir(ctx: Context, p: WorkerParameters) : CoroutineWorker(ctx, p) {
    override suspend fun doWork(): Result {
        Depot.rafraichir(applicationContext)
        WidgetDirect().updateAll(applicationContext)
        WidgetChaines().updateAll(applicationContext)
        return Result.success()
    }

    companion object {
        fun planifier(ctx: Context) {
            WorkManager.getInstance(ctx).enqueueUniquePeriodicWork(
                "rafraichir", ExistingPeriodicWorkPolicy.KEEP,
                PeriodicWorkRequestBuilder<Rafraichir>(30, TimeUnit.MINUTES).build())
        }
    }
}
