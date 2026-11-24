"""PDF_Viewer - offline PDF viewer.

Keep the top of this file free of heavy imports: the render processes
re-import it when they start.
"""
import sys
import multiprocessing


def main():
    from app.application import run
    sys.exit(run(sys.argv[1:]))


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
