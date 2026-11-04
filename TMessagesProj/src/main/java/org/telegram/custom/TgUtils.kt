package org.telegram.custom

import android.app.Activity
import android.content.Context
import android.util.Log
import android.view.View
import androidx.core.content.edit
import org.telegram.custom.dialog.AppDialogUtils.showCustomDialog
import org.telegram.custom.dialog.CustomCallBack
import org.telegram.custom.dialog.DownloadListOverlay
import org.telegram.messenger.AccountInstance
import org.telegram.messenger.FileLoader
import org.telegram.messenger.UserConfig
import org.telegram.ui.ActionBar.BaseFragment
import org.telegram.ui.DialogsActivity
import org.telegram.ui.LaunchActivity
import org.telegram.ui.PhotoViewer
import java.lang.ref.WeakReference

/**
 * create by ysz on 2023/7/14
 */

const val TAG="TgApp"

var dialogAct: DialogsActivity? = null

val sp get() = app.getSharedPreferences("tg_utils",Context.MODE_PRIVATE)
var isCancellingDownloads = false
    private set

@JvmOverloads
fun logStackTrace(prefix:String="logStackTrace stack"){
val stack=Log.getStackTraceString(Throwable())
Log.i(TAG,"$prefix=${stack}")
}


fun View?.showCustomDialog(){
    asActivity().showCustomDialog()
}

 fun Activity?.showCustomDialog(){
     this?:return
    showCustomDialog(this,object : CustomCallBack {
        override fun onSwitchTimeChange(switchTime: Int) {
            sp.edit {
                putInt(KEY_SWITCH_TIME, switchTime)
            }
        }

        override fun onSwitchCountChange(switchCount: Int) {
            sp.edit {
                putInt(KEY_SWITCH_COUNT, switchCount)
            }
        }

        override fun cancelDownload() {
           cancelAllDownload()
        }

        override fun enterDownloadAct() {
            val openList = Runnable {
                val fragment = LaunchActivity.getLastFragment()
                Log.i(TAG, "enterDownloadAct current fragment=$fragment")
                if (fragment == null || fragment.parentActivity == null) {
                    showToast("无法打开下载列表，请返回主界面后重试")
                } else if (fragment is DialogsActivity) {
                    fragment.showSearch(true, true, false)
                } else {
                    val downloads = DialogsActivity(null)
                    if (fragment.presentFragment(downloads, false, true)) {
                        downloads.showSearch(true, true, false)
                    } else {
                        showToast("页面正在切换，请稍后重试")
                    }
                }
            }
            if (PhotoViewer.hasInstance() && PhotoViewer.getInstance().isVisible) {
                if (!DownloadListOverlay.show(LaunchActivity.getLastFragment())) {
                    showToast("无法打开下载列表，请稍后重试")
                }
            } else {
                openList.run()
            }
        }

    })
}

fun cancelAllDownload(){
    if (isCancellingDownloads) return
    isCancellingDownloads = true
    FileLoader.cancelAllDownloads { count, keptVideo ->
        isCancellingDownloads = false
        val result = if (count > 0) "已取消 $count 个下载任务（含排队任务）" else "没有需要取消的下载任务"
        showToast(result + if (keptVideo) "，已保留当前视频" else "")
    }
}

/**
 * 设置点击切换快进方式
 */
fun View.setCustomSwitch(){
    setOnClickListener {
        val isNormal= !switchNormal
        sp.edit {
            putBoolean(KEY_IS_SWITCH_NORMAL, isNormal)
        }
        showToast("切换快进方式：${if (isNormal) "默认" else "分片"}")
    }
}

private const val KEY_SWITCH_TIME="switch_time"
//是否正常快进，否的话采用分片方式快进
private const val KEY_IS_SWITCH_NORMAL = "is_switch_normal"
//分片片段数
private const val KEY_SWITCH_COUNT = "switch_count"
private const val KEY_DOWNLOAD_BOOST="download_boost"

val switchTimeLong get() = sp.getInt(KEY_SWITCH_TIME,10)*1000
val switchTimeSec get() = sp.getInt(KEY_SWITCH_TIME,10)
val switchNormal get() = sp.getBoolean(KEY_IS_SWITCH_NORMAL, true)
val switchCount get() = sp.getInt(KEY_SWITCH_COUNT, 60).coerceAtLeast(2)
val downloadBoostEnabled get() = sp.getBoolean(KEY_DOWNLOAD_BOOST, true)

fun setDownloadBoost(enabled: Boolean) {
    sp.edit { putBoolean(KEY_DOWNLOAD_BOOST, enabled) }
    FileLoader.onDownloadSettingsChanged()
}

fun getAccountInstance(): AccountInstance? {
    return AccountInstance.getInstance(UserConfig.selectedAccount)
}
val <T> T.weakRef: WeakReference<T>
    get() = WeakReference(this)

// 归档确认后再置顶；使用当前页面账号，并显示各阶段的实际结果。
fun BaseFragment.archive(dialogId: Long) {
    messagesController.archiveAndPinDialog(dialogId) { message -> showToast(message) }
}
