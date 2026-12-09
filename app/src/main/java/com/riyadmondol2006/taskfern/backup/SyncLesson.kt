package com.riyadmondol2006.taskfern.backup

import com.riyadmondol2006.taskfern.university.Lesson
import kotlinx.serialization.Serializable
import java.time.LocalDate
import java.time.LocalTime

@Serializable
data class SyncLesson(
    val id: String,
    val source: String,
    val groupName: String,
    val subject: String,
    val lessonType: String?,
    val teacher: String?,
    val building: String?,
    val room: String?,
    val date: String,
    val start: String,
    val end: String,
    val subgroup: String?,
    val weekType: String?,
    val status: String,
) {
    constructor(lesson: Lesson) : this(
        lesson.id, lesson.source, lesson.groupName, lesson.subject, lesson.lessonType, lesson.teacher,
        lesson.building, lesson.room, lesson.date.toString(), lesson.start.toString(), lesson.end.toString(),
        lesson.subgroup, lesson.weekType, lesson.status,
    )

    fun toLesson() = Lesson(
        id, source, groupName, subject, lessonType, teacher, building, room, LocalDate.parse(date),
        LocalTime.parse(start), LocalTime.parse(end), subgroup, weekType, status, 0,
    )
}
