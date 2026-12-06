package com.statsmatchfocus.data.local

import android.content.Context
import androidx.room.Dao
import androidx.room.Database
import androidx.room.Entity
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.PrimaryKey
import androidx.room.Query
import androidx.room.Room
import androidx.room.RoomDatabase
import kotlinx.coroutines.flow.Flow

/**
 * Raw API responses keyed by request. Parsing happens on read with the same
 * parser as live data, so offline screens behave exactly like online ones.
 */
@Entity(tableName = "cached_response")
data class CachedResponse(
    @PrimaryKey val key: String,
    val json: String,
    val savedAtMillis: Long,
)

/** Something the user follows. Stored locally: no account is needed. */
@Entity(tableName = "follow", primaryKeys = ["kind", "targetId"])
data class FollowEntity(
    val kind: String,
    val targetId: String,
    val name: String,
    val sport: String?,
    /** Comma-separated alert kinds, e.g. "goal,red_card,final_score". */
    val alerts: String,
    val muted: Boolean,
    val createdAtMillis: Long,
)

@Dao
interface CacheDao {
    @Query("SELECT * FROM cached_response WHERE `key` = :key")
    suspend fun get(key: String): CachedResponse?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun put(entry: CachedResponse)

    @Query("DELETE FROM cached_response WHERE savedAtMillis < :olderThanMillis")
    suspend fun prune(olderThanMillis: Long)
}

@Dao
interface FollowDao {
    @Query("SELECT * FROM follow ORDER BY createdAtMillis")
    fun observeAll(): Flow<List<FollowEntity>>

    @Query("SELECT * FROM follow ORDER BY createdAtMillis")
    suspend fun all(): List<FollowEntity>

    @Query("SELECT * FROM follow WHERE kind = :kind AND targetId = :targetId")
    suspend fun find(kind: String, targetId: String): FollowEntity?

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun upsert(follow: FollowEntity)

    @Query("DELETE FROM follow WHERE kind = :kind AND targetId = :targetId")
    suspend fun delete(kind: String, targetId: String)
}

@Database(entities = [CachedResponse::class, FollowEntity::class], version = 1, exportSchema = true)
abstract class AppDatabase : RoomDatabase() {
    abstract fun cache(): CacheDao
    abstract fun follows(): FollowDao

    companion object {
        fun create(context: Context): AppDatabase =
            Room.databaseBuilder(context, AppDatabase::class.java, "statsmatchfocus.db").build()
    }
}
