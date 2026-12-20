package io.github.leox1111111.nfcstart

import io.github.leox1111111.nfcstart.data.AppJson
import io.github.leox1111111.nfcstart.model.PairingUri
import io.github.leox1111111.nfcstart.model.Setup
import io.github.leox1111111.nfcstart.model.SetupList
import io.github.leox1111111.nfcstart.model.Step
import io.github.leox1111111.nfcstart.model.TagUri
import io.github.leox1111111.nfcstart.net.WakeOnLan
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TagUriTest {
    @Test
    fun parsesValidUris() {
        assertEquals("abc123", TagUri.parse("nfcstart://run/abc123"))
        assertEquals("a-b_c", TagUri.parse("NFCSTART://RUN/a-b_c"))
        assertEquals("abc", TagUri.parse("nfcstart://run/abc/"))
        assertEquals("abc", TagUri.parse("  nfcstart://run/abc?x=1 "))
    }

    @Test
    fun rejectsInvalidUris() {
        listOf(
            null, "", "nfcstart://run/", "nfcstart://run/../x", "nfcstart://run/a b",
            "nfcstart://pair?h=1", "https://run/abc", "nfcstart://run/" + "a".repeat(65),
        ).forEach { assertNull("dla $it", TagUri.parse(it)) }
    }

    @Test
    fun buildRoundTrip() {
        val id = Setup.newId()
        assertEquals(12, id.length)
        assertEquals(id, TagUri.parse(TagUri.build(id)))
    }

    @Test(expected = IllegalArgumentException::class)
    fun buildRejectsBadId() {
        TagUri.build("zły/id")
    }
}

class PairingUriTest {
    @Test
    fun parsesAgentQrCode() {
        val c = PairingUri.parse("nfcstart://pair?h=192.168.1.10&p=8765&t=ab_c-1&n=laptop&m=aa%3Abb%3Acc%3Add%3Aee%3Aff")!!
        assertEquals("192.168.1.10", c.host)
        assertEquals(8765, c.port)
        assertEquals("ab_c-1", c.token)
        assertEquals("laptop", c.name)
        assertEquals("aa:bb:cc:dd:ee:ff", c.mac)
        assertEquals("http://192.168.1.10:8765", c.baseUrl)
        assertTrue(c.isPaired)
    }

    @Test
    fun rejectsIncomplete() {
        assertNull(PairingUri.parse("nfcstart://pair?h=1.2.3.4&p=8765"))
        assertNull(PairingUri.parse("nfcstart://pair?h=1.2.3.4&p=abc&t=x"))
        assertNull(PairingUri.parse("nfcstart://run/abc"))
        assertNull(PairingUri.parse("nfcstart://pair?h=1.2.3.4&p=99999&t=x"))
    }
}

class WakeOnLanTest {
    @Test
    fun magicPacketLayout() {
        val p = WakeOnLan.magicPacket("01:23:45:67:89:AB")
        assertEquals(102, p.size)
        for (i in 0 until 6) assertEquals(0xFF.toByte(), p[i])
        assertEquals(0x01.toByte(), p[6])
        assertEquals(0xAB.toByte(), p[101])
    }

    @Test
    fun macValidation() {
        assertTrue(WakeOnLan.isValidMac("01-23-45-67-89-ab"))
        assertFalse(WakeOnLan.isValidMac("01:23:45:67:89"))
        assertFalse(WakeOnLan.isValidMac("zz:23:45:67:89:ab"))
    }

    @Test
    fun broadcastAddress() {
        assertEquals("192.168.1.255", WakeOnLan.subnetBroadcast("192.168.1.20"))
        assertNull(WakeOnLan.subnetBroadcast("laptop.local"))
    }
}

class SetupJsonTest {
    @Test
    fun matchesAgentFormat() {
        val setup = Setup("praca", "Praca", listOf(Step(appId = "code.desktop", appName = "VS Code", delay = 2.0)))
        val json = AppJson.encodeToString(SetupList.serializer(), SetupList(setups = listOf(setup)))
        assertTrue(json.contains("\"app_id\":\"code.desktop\""))
        assertTrue(json.contains("\"updated_at\""))
        val agentJson = """{"updated_at": 1.5, "setups": [{"id": "praca", "name": "Praca",
            "steps": [{"app_id": "code.desktop", "app_name": "", "arg": "", "delay": 0.0}], "extra": 1}]}"""
        val parsed = AppJson.decodeFromString(SetupList.serializer(), agentJson)
        assertEquals("code.desktop", parsed.setups[0].steps[0].appId)
    }
}

class StepCompatTest {
    @Test
    fun oldStepsWithoutKindAreApps() {
        val old = """{"updated_at": 0, "setups": [{"id": "p", "name": "P",
            "steps": [{"app_id": "code.desktop", "app_name": "VS Code", "arg": "", "delay": 0.0}]}]}"""
        val step = AppJson.decodeFromString(SetupList.serializer(), old).setups[0].steps[0]
        assertEquals("app", step.kind)
        assertTrue(step.isApp)
        assertEquals("VS Code", step.label())
    }

    @Test
    fun actionLabelsAndJson() {
        val s = io.github.leox1111111.nfcstart.model.StepKind
        assertEquals("Głośność 40%", Step(kind = s.VOLUME, arg = "40").label())
        assertEquals("Motyw ciemny", Step(kind = s.THEME, arg = "dark").label())
        val json = AppJson.encodeToString(Step.serializer(), Step(kind = s.MUSIC, arg = "Ulubione", shuffle = true))
        assertTrue(json.contains("\"kind\":\"music\"") && json.contains("\"shuffle\":true"))
        assertTrue(s.closable(s.MUSIC) && !s.closable(s.VOLUME))
    }
}

class UpdateCheckerTest {
    @Test
    fun comparesNumerically() {
        val u = io.github.leox1111111.nfcstart.net.UpdateChecker
        assertTrue(u.isNewer("v0.2.0", "0.1.0"))
        assertTrue(u.isNewer("v0.10.0", "0.9.9"))
        assertFalse(u.isNewer("v0.2.0", "0.2.0"))
        assertFalse(u.isNewer("v0.1.9", "0.2.0"))
        assertTrue(u.isNewer("v1.0", "0.99.99"))
    }
}

class FileNameTest {
    @Test
    fun cleansAndEncodesNames() {
        val f = io.github.leox1111111.nfcstart.files.FileSender
        assertEquals("zdjęcie.jpg", f.cleanName("zdjęcie.jpg"))
        assertEquals("plik.pdf", f.cleanName("folder/plik.pdf"))
        assertEquals("a_b_.txt", f.cleanName("a:b?.txt"))
        assertEquals("plik", f.cleanName("  "))
        val e = io.github.leox1111111.nfcstart.net.FileUploader.encodeName("moje zdjęcie & co.jpg")
        assertEquals("moje%20zdj%C4%99cie%20%26%20co.jpg", e)
    }
}

class LockedModeTest {
    @Test
    fun oldSetupsWaitForUnlock() {
        val json = """{"setups": [{"id": "p", "name": "P", "steps": []}]}"""
        assertEquals("wait", AppJson.decodeFromString(SetupList.serializer(), json).setups[0].locked)
        val out = AppJson.encodeToString(Setup.serializer(), Setup("p", "P", locked = Setup.LOCKED_RUN))
        assertTrue(out.contains("\"locked\":\"run\""))
    }
}

class HistoryJsonTest {
    @Test
    fun parsesAgentHistory() {
        val json = """{"history": [{"id": "a1", "time": 1796500000.5, "setup": "Praca", "action": "stop",
            "source": "nfc", "state": "errors", "errors": 2, "hidden": true, "finished": 1.0, "setup_id": "x"}]}"""
        val e = AppJson.decodeFromString(io.github.leox1111111.nfcstart.model.HistoryList.serializer(), json).history[0]
        assertEquals("błędy: 2", e.stateLabel())
        assertTrue(e.hidden)
        val s = io.github.leox1111111.nfcstart.model.StepKind
        assertEquals("Uśpij komputer", Step(kind = s.SUSPEND).label())
    }
}

class TagAndThemeTest {
    @Test
    fun mifareClassicSak() {
        val t = io.github.leox1111111.nfcstart.nfc.TagInspector
        assertTrue(t.isMifareClassicSak(0x08) && t.isMifareClassicSak(0x18))
        assertFalse(t.isMifareClassicSak(0x00)) // NTAG / Ultralight
    }

    @Test
    fun themesById() {
        val th = io.github.leox1111111.nfcstart.Themes
        assertEquals("matrix", th.byId("matrix").id)
        assertEquals("cyberpunk", th.byId("nieznany").id)
        assertEquals(3, th.ALL.size)
    }
}

class WindowsJsonTest {
    @Test
    fun parsesWindowsAndFocus() {
        val json = """{"windows":[{"id":123456789012,"title":"YouTube","wm_class":"firefox","app_id":"firefox_firefox.desktop","minimized":false,"focused":true}]}"""
        val w = AppJson.decodeFromString(io.github.leox1111111.nfcstart.model.WindowList.serializer(), json).windows[0]
        assertEquals(123456789012L, w.id)
        assertTrue(w.focused)
        val old = AppJson.decodeFromString(Setup.serializer(), """{"id":"p","name":"P"}""")
        assertEquals("", old.focus)
    }
}

class ChildTest {
    @Test
    fun parsesChildPairing() {
        val c = io.github.leox1111111.nfcstart.child.ChildComputer.parse(
            "nfcstart://child?h=192.168.1.20&p=8766&t=abc_D-1&n=LapTom&u=stef")!!
        assertEquals("192.168.1.20", c.host)
        assertEquals("stef", c.user)
        assertEquals("http://192.168.1.20:8766", c.baseUrl)
        assertNull(io.github.leox1111111.nfcstart.child.ChildComputer.parse("nfcstart://pair?h=1&p=1&t=x"))
    }

    @Test
    fun parsesChildStatusAndConfig() {
        val st = AppJson.decodeFromString(io.github.leox1111111.nfcstart.child.ChildStatus.serializer(),
            """{"version":"2.0","user":"stef","logged_in":true,"active":false,"used_today":45,"daily_limit":120,
               "bonus_today":30,"remaining":105,"in_hours":true,"paused":false,"block_until":null,
               "apps":[{"name":"steam","rule":"pn-sob 15:30-16:30","allowed_now":false,"found":true}],"week":[1,2,3,4,5,6,45]}""")
        assertEquals(105, st.remaining)
        assertFalse(st.apps[0].allowedNow)
        val cfg = io.github.leox1111111.nfcstart.child.ChildConfig(dailyLimit = 90, hours = mapOf("pn-pt" to "14:00-19:00", "nd" to ""))
        val json = AppJson.encodeToString(io.github.leox1111111.nfcstart.child.ChildConfig.serializer(), cfg)
        assertTrue(json.contains("\"daily_limit\":90") && json.contains("\"nd\":\"\""))
    }
}
