package com.riyadmondol2006.taskfern.university

import androidx.room.*
import kotlinx.coroutines.flow.Flow
import java.time.LocalDate
import java.time.LocalTime

data class LessonStart(val date: LocalDate, val start: LocalTime, val subgroup: String?, val subject: String)

@Dao
interface UniversityDao {
    @Query("SELECT * FROM university_events ORDER BY id")
    suspend fun exportForSync(): List<Lesson>

    @Query("DELETE FROM university_events")
    suspend fun clearForSync()

    @Upsert suspend fun upsert(lessons: List<Lesson>)
    @Query("SELECT * FROM university_events WHERE groupName=:groupName ORDER BY date, start, subject")
    suspend fun snapshot(groupName: String): List<Lesson>

    @Query("SELECT * FROM university_events WHERE groupName=:groupName AND date BETWEEN :from AND :to ORDER BY date, start, subject")
    fun period(groupName: String, from: LocalDate, to: LocalDate): Flow<List<Lesson>>

    @Query("""
        SELECT DISTINCT date, start, subgroup, subject FROM university_events
        WHERE groupName = :groupName AND status = 'scheduled' AND date BETWEEN :from AND :to
    """)
    suspend fun scheduledStarts(groupName: String, from: LocalDate, to: LocalDate): List<LessonStart>

    @Query("SELECT DISTINCT subject FROM university_events WHERE groupName=:groupName ORDER BY subject")
    fun subjects(groupName: String): Flow<List<String>>

    @Query("SELECT * FROM university_events WHERE id=:id")
    suspend fun get(id: String): Lesson?
}
