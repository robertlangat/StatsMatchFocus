package com.statsmatchfocus.data

import com.statsmatchfocus.data.local.CacheDao
import com.statsmatchfocus.data.local.CachedResponse
import kotlinx.coroutines.test.runTest
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/** Offline behaviour: the last good response is shown with its save time and the refresh error. */
class SportsRepositoryTest {
    private val server = MockWebServer()
    private val cache = FakeCacheDao()
    private var now = Instant.parse("2026-12-06T11:50:00Z")
    private lateinit var repo: SportsRepository
    private val scoresJson = requireNotNull(javaClass.getResource("/scores_today.json")).readText()
    private val day = LocalDate.of(2026, 12, 6)
    private val zone = ZoneId.of("Africa/Nairobi")

    @Before
    fun setUp() {
        server.start()
        repo = SportsRepository(ApiClient(server.url("/").toString()), cache) { now }
    }

    @After
    fun tearDown() = server.shutdown()

    @Test
    fun successIsCachedAndSendsLocalDateAndZone() = runTest {
        server.enqueue(MockResponse().setBody(scoresJson))
        val result = repo.scores(day, zone, setOf("demo-fb-nbr"), emptySet())
        assertNotNull(result.data)
        assertNull(result.error)
        val path = server.takeRequest().path!!
        assertEquals(true, path.contains("date=2026-12-06"))
        assertEquals(true, path.contains("tz=Africa%2FNairobi"))
        assertEquals(true, path.contains("teams=demo-fb-nbr"))
        assertNotNull(cache.get(repo.scoresKey(day, zone)))
    }

    @Test
    fun failureFallsBackToCacheAndReportsWhenItWasSaved() = runTest {
        server.enqueue(MockResponse().setBody(scoresJson))
        repo.scores(day, zone, emptySet(), emptySet())
        val savedAt = now
        now = now.plusSeconds(600)
        server.enqueue(MockResponse().setResponseCode(503))
        val result = repo.scores(day, zone, emptySet(), emptySet())
        assertNotNull("cached data still shown", result.data)
        assertEquals(savedAt, result.savedAt)
        assertEquals("Data is temporarily unavailable", result.error)
    }

    @Test
    fun failureWithoutCacheHasNoDataButAnError() = runTest {
        server.enqueue(MockResponse().setResponseCode(500))
        val result = repo.scores(day.plusDays(3), zone, emptySet(), emptySet())
        assertNull(result.data)
        assertNotNull(result.error)
    }

    @Test
    fun malformedBodyDoesNotOverwriteGoodCache() = runTest {
        server.enqueue(MockResponse().setBody(scoresJson))
        repo.scores(day, zone, emptySet(), emptySet())
        server.enqueue(MockResponse().setBody("<html>proxy error</html>"))
        val result = repo.scores(day, zone, emptySet(), emptySet())
        assertNotNull(result.data)
        assertNotNull(result.error)
        assertEquals(scoresJson, cache.get(repo.scoresKey(day, zone))!!.json)
    }
}

private class FakeCacheDao : CacheDao {
    private val rows = mutableMapOf<String, CachedResponse>()
    override suspend fun get(key: String) = rows[key]
    override suspend fun put(entry: CachedResponse) { rows[entry.key] = entry }
    override suspend fun prune(olderThanMillis: Long) { rows.values.removeAll { it.savedAtMillis < olderThanMillis } }
}
