package org.telegram.custom.dialog

import android.app.Activity
import android.app.AlertDialog
import android.content.ClipData
import android.content.Intent
import androidx.core.content.FileProvider
import org.telegram.custom.download.DownloadAuditRecorder
import org.telegram.messenger.AndroidUtilities
import org.telegram.messenger.ApplicationLoader
import java.util.Locale
import android.content.Context
import android.view.LayoutInflater
import androidx.core.widget.addTextChangedListener
import org.telegram.custom.*
import org.telegram.custom.download.DownloadBenchmark
import org.telegram.custom.download.DownloadTrafficAudit
import org.telegram.custom.download.DownloadProfile
import org.telegram.messenger.FileLoader
import org.telegram.messenger.databinding.DialogCustomBinding

/**
 * create by ysz on 2023/7/14
 */
object AppDialogUtils {
    
    fun showCustomDialog(context: Context, callBack: CustomCallBack){
        runSafe {
            val binding = DialogCustomBinding.inflate(LayoutInflater.from(context))
            val dialog = AlertDialog.Builder(context).setView(binding.root).setCancelable(true)
                .show()
            DownloadTrafficAudit.setDialogVisible(true)
            binding.etSwitchTime.setText("$switchTimeSec")
            binding.etSwitchTime.addTextChangedListener(afterTextChanged = {
                val time=it?.toString()?.toIntOrNull()?:return@addTextChangedListener
                callBack.onSwitchTimeChange(time)
            })
            binding.etSwitchCount.setText("$switchCount")
            binding.etSwitchCount.addTextChangedListener(afterTextChanged = {
                val count=it?.toString()?.toIntOrNull()?:return@addTextChangedListener
                callBack.onSwitchCountChange(count)
            })
            binding.btnCancelDownload.setOnClickListener {
                runSafe {
                    callBack.cancelDownload()
                }
            }
            binding.btnCancelDownload.text = if (FileLoader.isVideoPlaybackActive()) "取消其他下载" else "取消全部下载"
            binding.btnDownloadAnomalies.setOnClickListener { showDownloadAudit(context) }
            binding.btnEnterDownload.setOnClickListener {
                dialog.dismiss()
                callBack.enterDownloadAct()
            }

            // 视频播放独占下载始终生效，不受下载优化开关控制。
            binding.switchDownloadBoost.isChecked = downloadBoostEnabled
            binding.switchDownloadBoost.setOnCheckedChangeListener { _, isChecked ->
                setDownloadBoost(isChecked)
            }
            binding.tvDownloadCurrentProfile.setOnClickListener {
                AlertDialog.Builder(context)
                    .setTitle("手动方案（分片 KB × 并发）")
                    .setSingleChoiceItems(DownloadBenchmark.getProfileChoices(), DownloadBenchmark.getSelectedProfile().ordinal) { chooser, position ->
                        DownloadBenchmark.selectProfile(DownloadProfile.values()[position])
                        chooser.dismiss()
                    }
                    .setNeutralButton("清空测速") { _, _ -> DownloadBenchmark.clearResults() }
                    .setNegativeButton("取消", null)
                    .show()
            }
            binding.btnRestartDownloadTest.setOnClickListener {
                val enabled = !DownloadBenchmark.isAutoEnabled()
                DownloadBenchmark.setAutoEnabled(enabled)
                if (enabled) showToast("已开启轮测，打开未缓存视频即可测试")
            }
            val refreshDownloadStats = object : Runnable {
                override fun run() {
                    if (!dialog.isShowing) return
                    binding.btnCancelDownload.text = if (FileLoader.isVideoPlaybackActive()) "取消其他下载" else "取消全部下载"
                    binding.btnCancelDownload.isEnabled = !isCancellingDownloads
                    binding.tvDownloadRealtimeSpeed.text = DownloadBenchmark.getRealtimeSpeedText()
                    binding.tvDownloadCurrentProfile.text = DownloadBenchmark.getCurrentProfileText()
                    binding.tvDownloadTestStatus.text = DownloadBenchmark.getStatusText()
                    binding.tvDownloadTestResults.text = DownloadBenchmark.getResultsSummaryText()
                    binding.btnRestartDownloadTest.text = if (DownloadBenchmark.isAutoEnabled()) "停止轮测" else "开始轮测"
                    binding.switchDownloadBoost.isChecked = downloadBoostEnabled
                    binding.root.postDelayed(this, 1000)
                }
            }
            dialog.setOnDismissListener {
                binding.root.removeCallbacks(refreshDownloadStats)
                DownloadTrafficAudit.setDialogVisible(false)
            }
            binding.root.post(refreshDownloadStats)
        }
    }

    private fun showDownloadAudit(context: Context) {
        val records = AlertDialog.Builder(context)
            .setTitle("下载异常记录")
            .setMessage("正在读取本地记录…")
            .setPositiveButton("分享", null)
            .setNeutralButton("清空", null)
            .setNegativeButton("关闭", null)
            .show()
        val share = records.getButton(AlertDialog.BUTTON_POSITIVE)
        val clear = records.getButton(AlertDialog.BUTTON_NEUTRAL)
        var summaryMessage = "正在读取本地记录…"
        var status: String? = null
        var canClear = false
        var busy = false
        var actionRequest = 0
        var summaryRequest = 0
        var timeout: Runnable? = null
        fun available() = records.isShowing && (context !is Activity || (!context.isFinishing && !context.isDestroyed))
        fun render() {
            records.setMessage(status?.let { "$it\n\n$summaryMessage" } ?: summaryMessage)
            share.text = if (busy) "处理中…" else "分享"
            // Empty records or a recording failure must still allow exporting device/context information.
            share.isEnabled = !busy
            clear.isEnabled = !busy && canClear
        }
        fun stopTimeout() {
            timeout?.let { AndroidUtilities.cancelRunOnUIThread(it) }
            timeout = null
        }
        fun beginAction(message: String): Int {
            stopTimeout()
            val request = ++actionRequest
            ++summaryRequest
            busy = true
            status = message
            render()
            timeout = Runnable {
                if (available() && request == actionRequest) {
                    ++actionRequest // A late callback must never open a stale share chooser.
                    busy = false
                    status = "处理等待超时，可点击重试。若反复出现，请重启应用后再试。"
                    timeout = null
                    DownloadTrafficAudit.anomaly("audit_action_timeout", -1, null, "request=$request")
                    render()
                }
            }.also { AndroidUtilities.runOnUIThread(it, 15000) }
            return request
        }
        fun finishAction(request: Int, message: String?): Boolean {
            if (!available() || request != actionRequest) return false
            stopTimeout()
            busy = false
            status = message
            render()
            return true
        }
        fun refresh() {
            val request = ++summaryRequest
            DownloadAuditRecorder.getSummary { summary, error ->
                if (!available() || request != summaryRequest) return@getSummary
                summaryMessage = if (summary == null) {
                    (error ?: "读取记录失败") + "。仍可点击分享导出可用的诊断信息。"
                } else {
                    "自动保存最近约 2 MB 下载日志，重启后保留，与优化开关无关。\n" +
                        "已保留：" + String.format(Locale.US, "%.2f MB", summary.bytes / (1024.0 * 1024)) +
                        " · 异常记录：" + summary.anomalies + " 条\n\n" +
                        (if (summary.recent.isEmpty()) "暂未检测到异常。也可以分享下载现场用于分析。" else "最近异常：\n" + summary.recent) +
                        "\n\n此处仅预览最近 5 条异常；分享会导出当前保留的全部日志和下载现场，包含设备、应用版本。旧记录超出容量后会覆盖。" +
                        (if (error == null) "" else "\n\n$error。分享文件将注明记录可能不完整。")
                }
                canClear = summary != null && summary.bytes > 0
                render()
            }
        }
        share.setOnClickListener {
            if (busy) return@setOnClickListener
            val request = beginAction("正在导出记录，请稍候…")
            DownloadTrafficAudit.event("audit_share_begin", -1, null, "phase=export")
            DownloadAuditRecorder.export { file, error ->
                if (!available() || request != actionRequest) return@export
                if (file == null) {
                    finishAction(request, error ?: "导出失败，可点击分享重试。")
                    refresh()
                    return@export
                }
                var phase = "创建分享链接"
                try {
                    val uri = FileProvider.getUriForFile(context, ApplicationLoader.getApplicationId() + ".provider", file)
                    val send = Intent(Intent.ACTION_SEND).apply {
                        type = "text/plain"
                        putExtra(Intent.EXTRA_STREAM, uri)
                        clipData = ClipData.newRawUri("下载异常记录", uri)
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    }
                    val chooser = Intent.createChooser(send, "分享下载异常记录").apply {
                        clipData = send.clipData
                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                        if (context !is Activity) addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                    phase = "打开系统分享"
                    context.startActivity(chooser)
                    DownloadTrafficAudit.event("audit_share_launched", -1, null, "bytes=" + file.length())
                    finishAction(request, "已请求打开系统分享。如未显示，可再次点击分享重试。")
                } catch (e: Exception) {
                    DownloadTrafficAudit.anomaly("audit_share_failed", -1, null, "phase=$phase cause=" + e.javaClass.simpleName)
                    finishAction(request, "$phase 失败（${e.javaClass.simpleName}）。可点击分享重试，请确认已安装可接收文本文件的应用。")
                }
                refresh()
            }
        }
        clear.setOnClickListener {
            AlertDialog.Builder(context)
                .setMessage("清空已保存的下载日志？之后会继续自动记录。")
                .setPositiveButton("清空") { _, _ ->
                    if (!available() || busy) return@setPositiveButton
                    val request = beginAction("正在清空记录…")
                    DownloadAuditRecorder.clear { _, error ->
                        if (finishAction(request, error)) refresh()
                    }
                }
                .setNegativeButton("取消", null)
                .show()
        }
        records.setOnDismissListener {
            ++actionRequest
            ++summaryRequest
            stopTimeout()
        }
        render()
        refresh()
    }
}
interface CustomCallBack{
    fun onSwitchTimeChange(switchTime:Int)
    fun onSwitchCountChange(switchCount:Int)
    fun cancelDownload()
    fun enterDownloadAct()
}
