
/*
 * =========================================================
 * NAVION DEMO LAB
 *
 * Suggested instruction clipboard functionality.
 * =========================================================
 */

(function () {

    "use strict";


    // =====================================================
    // Clipboard utility
    // =====================================================

    async function copyInstruction(textarea) {

        const instruction = textarea.value.trim();

        if (!instruction) {

            return false;

        }


        // Modern clipboard API.

        if (
            navigator.clipboard &&
            window.isSecureContext
        ) {

            try {

                await navigator.clipboard.writeText(
                    instruction
                );

                return true;

            } catch (error) {

                // Continue to the fallback mechanism.

            }

        }


        // Fallback for older browser environments.

        textarea.focus();

        textarea.select();

        textarea.setSelectionRange(
            0,
            textarea.value.length
        );


        try {

            return document.execCommand("copy");

        } catch (error) {

            return false;

        }

    }


    // =====================================================
    // Individual instruction controls
    // =====================================================

    function initializeInstructionControls(container) {

        const textarea = container.querySelector(
            ".demo-instruction-text"
        );

        if (!textarea) {

            return;

        }


        // Prevent duplicate initialization.

        if (
            container.querySelector(
                ".demo-copy-button"
            )
        ) {

            return;

        }


        // Create the copy button.

        const button = document.createElement(
            "button"
        );

        button.type = "button";

        button.className = (
            "button button-secondary button-small " +
            "demo-copy-button"
        );

        button.textContent = "Copy Instruction";

        button.setAttribute(
            "aria-controls",
            textarea.id
        );


        // Accessible clipboard feedback.

        const feedback = document.createElement(
            "span"
        );

        feedback.className = "sr-only";

        feedback.setAttribute(
            "role",
            "status"
        );

        feedback.setAttribute(
            "aria-live",
            "polite"
        );


        let resetTimer = null;


        // =================================================
        // Copy button interaction
        // =================================================

        button.addEventListener(
            "click",
            async function () {

                if (resetTimer !== null) {

                    window.clearTimeout(
                        resetTimer
                    );

                }

                button.disabled = true;

                button.textContent = "Copying...";

                feedback.textContent = "";


                const copied = await copyInstruction(
                    textarea
                );


                if (copied) {

                    button.textContent = "Copied!";

                    button.dataset.copied = "true";

                    feedback.textContent = (
                        "Navigation instruction copied " +
                        "to the clipboard."
                    );

                } else {

                    button.textContent = "Press Ctrl+C";

                    button.dataset.copied = "false";

                    feedback.textContent = (
                        "Automatic copying was unavailable. " +
                        "The instruction is selected. " +
                        "Copy it manually."
                    );

                    textarea.focus();

                    textarea.select();

                }


                button.disabled = false;


                if (copied) {

                    button.focus();

                }


                // Restore the default button state.

                resetTimer = window.setTimeout(
                    function () {

                        button.textContent = (
                            "Copy Instruction"
                        );

                        button.removeAttribute(
                            "data-copied"
                        );

                        feedback.textContent = "";

                        resetTimer = null;

                    },
                    2500
                );

            }
        );


        // Insert the controls immediately before
        // the suggested instruction textarea.

        container.insertBefore(
            button,
            textarea
        );

        container.appendChild(
            feedback
        );

    }


    // =====================================================
    // Demo Lab initialization
    // =====================================================

    function initializeDemoLab() {

        const demoPage = document.getElementById(
            "demo-lab"
        );

        if (!demoPage) {

            return;

        }


        const instructionContainers = (
            demoPage.querySelectorAll(
                ".demo-sample-instruction"
            )
        );


        instructionContainers.forEach(
            initializeInstructionControls
        );

    }


    // =====================================================
    // Application startup
    // =====================================================

    if (document.readyState === "loading") {

        document.addEventListener(
            "DOMContentLoaded",
            initializeDemoLab,
            { once: true }
        );

    } else {

        initializeDemoLab();

    }

})();
