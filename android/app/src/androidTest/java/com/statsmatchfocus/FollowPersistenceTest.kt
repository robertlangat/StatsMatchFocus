package com.statsmatchfocus

import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.statsmatchfocus.core.AlertKinds
import com.statsmatchfocus.core.Follow
import com.statsmatchfocus.core.FollowKind
import com.statsmatchfocus.core.Sport
import com.statsmatchfocus.data.FollowRepository
import com.statsmatchfocus.data.local.AppDatabase
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

/** "Follow a team and see it after restarting": follows live in an on-disk Room database. */
@RunWith(AndroidJUnit4::class)
class FollowPersistenceTest {
    @Test
    fun followsSurviveReopeningTheDatabase() = runBlocking {
        val context = ApplicationProvider.getApplicationContext<android.content.Context>()
        val name = "follow-persistence-test.db"
        context.deleteDatabase(name)
        val first = Room.databaseBuilder(context, AppDatabase::class.java, name).build()
        FollowRepository(first.follows()).follow(
            Follow(FollowKind.TEAM, "demo-fb-nbr", "Northbridge Rovers", Sport.FOOTBALL, setOf(AlertKinds.GOAL)))
        first.close()

        val reopened = Room.databaseBuilder(context, AppDatabase::class.java, name).build()
        val follows = FollowRepository(reopened.follows()).all()
        assertEquals(listOf("demo-fb-nbr"), follows.map { it.id })
        assertEquals(setOf(AlertKinds.GOAL), follows.single().alerts)
        reopened.close()
        context.deleteDatabase(name)
    }
}
