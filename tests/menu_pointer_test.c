/* The menus' pointer (game/menu_pointer.c): hit-testing the last frame's lines, stepping the cursor to the line
   pointed at, or on a screen that takes jumps putting it there in one move, a click confirmed only once the
   cursor is there, and keys left alone while the mouse is still. */
#include <stdio.h>
#include <stdlib.h>

#include "port/menu_pointer.h"

static int failures;

#define CHECK(condition)                                                                                       \
    do {                                                                                                       \
        if (!(condition)) {                                                                                    \
            fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #condition);                                    \
            failures++;                                                                                        \
        }                                                                                                      \
    } while (0)

/* a menu frame of `lines` lines, 24 pixels apart, from y 40, x 40 to 232, as the System screen draws them; with
   `jumps`, a screen that takes jumps */
static MenuPointerMove frame_of(int cursor_line, int jumps, int lines) {
    MenuPointerMove move;
    int line;

    port_menu_pointer_begin(640, 224);
    move = port_menu_pointer_step(cursor_line, jumps);
    for (line = 0; line < lines; line++) {
        port_menu_pointer_line(line, 40, 40 + 24 * line, 232, 64 + 24 * line);
    }
    return move;
}

/* five lines, stepped */
static MenuPointerMove frame(int cursor_line) {
    return frame_of(cursor_line, 0, 5);
}

/* the mouse at a pixel of the 640 x 224 screen */
static void mouse_at(int x, int y, int moved, int clicks) {
    port_menu_pointer_mouse((x + 0.5) / 640.0, (y + 0.5) / 224.0, moved, clicks);
}

static void test_hover_steps_to_line(void) {
    MenuPointerMove move;
    int cursor = 0;
    int frames;

    frame(cursor); /* the lines are drawn once */
    mouse_at(100, 40 + 24 * 3 + 5, 1, 0);
    for (frames = 0; frames < 10; frames++) {
        move = frame(cursor);
        CHECK(!move.confirm);
        cursor += move.step;
        mouse_at(100, 40 + 24 * 3 + 5, 0, 0);
    }
    CHECK(cursor == 3);
}

static void test_still_mouse_leaves_keys_alone(void) {
    MenuPointerMove move;

    mouse_at(100, 40 + 5, 1, 0);
    move = frame(2);
    CHECK(move.step == -1);
    move = frame(0); /* reached */
    CHECK(move.step == 0);
    mouse_at(100, 40 + 5, 0, 0);
    move = frame(4); /* the keys moved the cursor; the mouse did not move */
    CHECK(move.step == 0 && !move.confirm);
}

static void test_click_confirms_on_arrival(void) {
    MenuPointerMove move;

    mouse_at(100, 40 + 24 * 2 + 1, 1, 1);
    move = frame(0);
    CHECK(move.step == 1 && !move.confirm);
    move = frame(1);
    CHECK(move.step == 1 && !move.confirm);
    move = frame(2);
    CHECK(move.step == 0 && move.confirm);
    mouse_at(100, 40 + 24 * 2 + 1, 0, 0);
    move = frame(2);
    CHECK(!move.confirm); /* once */
}

static void test_click_on_nothing(void) {
    MenuPointerMove move;

    mouse_at(400, 100, 1, 1);
    move = frame(1);
    CHECK(move.step == 0 && !move.confirm);
    move = frame(1);
    CHECK(move.step == 0 && !move.confirm);
}

static void test_unreachable_line_given_up(void) {
    MenuPointerMove move;
    int frames;
    int stepped = 0;

    mouse_at(100, 40 + 24 * 4 + 1, 1, 1);
    for (frames = 0; frames < 100; frames++) {
        move = frame(1); /* the screen never moves its cursor */
        stepped += move.step != 0;
        CHECK(!move.confirm);
        mouse_at(100, 40 + 24 * 4 + 1, 0, 0);
    }
    CHECK(stepped > 0 && stepped < 100);
}

static void test_active_only_while_stepping(void) {
    int vblanks;

    frame(0);
    mouse_at(100, 50, 0, 0);
    CHECK(port_menu_pointer_active());
    for (vblanks = 0; vblanks < 10; vblanks++) {
        mouse_at(100, 50, 0, 0);
    }
    CHECK(!port_menu_pointer_active());
}

/* A screen that draws its lines before it reads its buttons (the save point's save list) reports the cursor a
   frame late: the press of one frame moves the cursor in the next, which still shows the old place. The pointer
   must not press again before its step shows, or it carries the cursor past the line and back for good. */
static void test_late_cursor_settles(void) {
    MenuPointerMove move;
    int cursor = 0;  /* where the screen's cursor is */
    int pressed = 0; /* the step pressed last frame, read by the screen this frame */
    int frames;
    int turns = 0;
    int last_step = 0;
    int passed = 0;

    frame(cursor);
    mouse_at(100, 40 + 24 * 1 + 5, 1, 0); /* onto line 1 */
    for (frames = 0; frames < 40; frames++) {
        int shown = cursor; /* drawn before the buttons are read */

        move = frame(shown);
        cursor += pressed;
        pressed = move.step;
        if (move.step != 0 && last_step != 0 && move.step != last_step) {
            turns++;
        }
        if (move.step != 0) {
            last_step = move.step;
        }
        passed += cursor > 1;
        mouse_at(100, 40 + 24 * 1 + 5 + (frames & 1), 1, 0); /* and moved a little, a pixel each frame */
    }
    CHECK(cursor == 1);
    CHECK(passed == 0);
    CHECK(turns == 0);
}

/* A pointed move on a seven-row list (the item list's page): the frames that move the cursor, stepped or jumped,
   from the top row to the bottom one; the cursor follows the move in the same frame. */
static int moves_to_bottom(int jumps) {
    MenuPointerMove move;
    int cursor = 0;
    int moves = 0;
    int frames;

    frame_of(cursor, jumps, 7);
    mouse_at(100, 40 + 24 * 6 + 5, 1, 0);
    for (frames = 0; frames < 20; frames++) {
        move = frame_of(cursor, jumps, 7);
        if (move.step != 0) {
            cursor += move.step;
            moves++;
        }
        if (move.jump >= 0) {
            cursor = move.jump;
            moves++;
        }
        mouse_at(100, 40 + 24 * 6 + 5, 0, 0);
    }
    CHECK(cursor == 6);
    return moves;
}

static void test_jump_in_one_move(void) {
    int stepped = moves_to_bottom(0);
    int jumped = moves_to_bottom(1);

    printf("menu_pointer_test: top to bottom of 7 rows: %d steps, %d jump\n", stepped, jumped);
    CHECK(stepped == 6);
    CHECK(jumped == 1);
}

/* a screen that takes jumps is never stepped, and is told the line, not a direction */
static void test_jump_is_the_line(void) {
    MenuPointerMove move;

    frame_of(0, 1, 7);
    mouse_at(100, 40 + 24 * 4 + 5, 1, 0);
    move = frame_of(0, 1, 7);
    CHECK(move.jump == 4 && move.step == 0 && !move.confirm);
    move = frame_of(4, 1, 7); /* there */
    CHECK(move.jump == -1 && move.step == 0 && !move.confirm);
    mouse_at(100, 40 + 24 * 1 + 5, 1, 0); /* back up, past nothing */
    move = frame_of(4, 1, 7);
    CHECK(move.jump == 1 && move.step == 0);
    move = frame_of(1, 1, 7);
    CHECK(move.jump == -1);
}

static void test_click_jumps_then_confirms(void) {
    MenuPointerMove move;

    frame_of(0, 1, 7);
    mouse_at(100, 40 + 24 * 5 + 1, 1, 1);
    move = frame_of(0, 1, 7);
    CHECK(move.jump == 5 && !move.confirm);
    mouse_at(100, 40 + 24 * 5 + 1, 0, 0);
    move = frame_of(5, 1, 7);
    CHECK(move.jump == -1 && move.confirm);
    move = frame_of(5, 1, 7);
    CHECK(!move.confirm); /* once */
}

/* the late screen (the save point's list) with jumps: the jump shows a frame late; it is not made again meanwhile */
static void test_late_cursor_jumps_once(void) {
    MenuPointerMove move;
    int cursor = 0;
    int pending = -1; /* the jump made last frame, taken by the screen this frame */
    int frames;
    int jumps = 0;

    frame_of(cursor, 1, 3);
    mouse_at(100, 40 + 24 * 2 + 5, 1, 0); /* onto row 2 */
    for (frames = 0; frames < 20; frames++) {
        int shown = cursor; /* drawn before the buttons are read */

        move = frame_of(shown, 1, 3);
        if (pending >= 0) {
            cursor = pending;
        }
        pending = move.jump;
        jumps += move.jump >= 0;
        CHECK(move.step == 0);
        mouse_at(100, 40 + 24 * 2 + 5 + (frames & 1), 1, 0);
    }
    CHECK(cursor == 2);
    CHECK(jumps == 1);
}

/* a jump the screen does not take (its input shut, a fade) is made again now and then, then given up */
static void test_jump_not_taken(void) {
    MenuPointerMove move;
    int frames;
    int jumped = 0;

    frame_of(1, 1, 5);
    mouse_at(100, 40 + 24 * 3 + 1, 1, 1);
    for (frames = 0; frames < 100; frames++) {
        move = frame_of(1, 1, 5);
        jumped += move.jump >= 0;
        CHECK(!move.confirm && move.step == 0);
        mouse_at(100, 40 + 24 * 3 + 1, 0, 0);
    }
    CHECK(jumped > 1 && jumped < 20);
    move = frame_of(1, 1, 5);
    CHECK(move.jump == -1); /* given up */
}

int main(void) {
    test_hover_steps_to_line();
    test_still_mouse_leaves_keys_alone();
    test_click_confirms_on_arrival();
    test_click_on_nothing();
    test_unreachable_line_given_up();
    test_active_only_while_stepping();
    test_late_cursor_settles();
    test_jump_in_one_move();
    test_jump_is_the_line();
    test_click_jumps_then_confirms();
    test_late_cursor_jumps_once();
    test_jump_not_taken();
    if (failures != 0) {
        fprintf(stderr, "menu_pointer_test: %d failed\n", failures);
        return EXIT_FAILURE;
    }
    printf("menu_pointer_test: ok\n");
    return EXIT_SUCCESS;
}
